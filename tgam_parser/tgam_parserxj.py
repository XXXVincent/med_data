import serial
import matplotlib.pyplot as plt
import matplotlib.animation as animation
import threading
import time
import numpy as np
import mne
from scipy import signal
from matplotlib.widgets import Button
import queue

# 频带定义 - 使用半开区间避免边界重叠
eeg_bands = {
    'delta': (0.5, 4),    # 0.5-4Hz
    'theta': (4, 8),      # 4-8Hz
    'alpha': (8, 13),     # 8-13Hz
    'beta': (13, 30),     # 13-30Hz
    'gamma': (30, 100)    # 30-100Hz
}

class Parser:
    PARSER_CODE_POOR_SIGNAL = 2
    PARSER_CODE_HEARTRATE = 3
    PARSER_CODE_CONFIGURATION = 4
    PARSER_CODE_RAW = 128
    PARSER_CODE_DEBUG_ONE = 132
    PARSER_CODE_DEBUG_TWO = 133
    PARSER_CODE_EEG_POWER = 131
    PST_PACKET_CHECKSUM_FAILED = -2
    PST_NOT_YET_COMPLETE_PACKET = 0
    PST_PACKET_PARSED_SUCCESS = 1
    MESSAGE_READ_RAW_DATA_PACKET = 17
    MESSAGE_READ_DIGEST_DATA_PACKET = 18
    RAW_DATA_BYTE_LENGTH = 2
    PARSER_SYNC_BYTE = 170
    PARSER_EXCODE_BYTE = 85
    MULTI_BYTE_CODE_THRESHOLD = 127
    PARSER_STATE_SYNC = 1
    PARSER_STATE_SYNC_CHECK = 2
    PARSER_STATE_PAYLOAD_LENGTH = 3
    PARSER_STATE_PAYLOAD = 4
    PARSER_STATE_CHKSUM = 5

    def __init__(self):
        self.parserStatus = self.PARSER_STATE_SYNC
        self.payloadLength = 0
        self.payloadBytesReceived = 0
        self.payloadSum = 0
        self.checksum = 0
        self.payload = bytearray(256)
        self.raw_data = []  # 用于实时绘图的数据
        self.all_raw_data = []  # 用于保存的所有原始数据
        self.packet_count = 0  # 仅负责计数，不负责计算
        self.start_time = None

    def parseByte(self, buffer):
        buffer_val = buffer & 0xFF
        
        if self.parserStatus == self.PARSER_STATE_SYNC:
            if buffer_val != self.PARSER_SYNC_BYTE:
                return 0
            self.parserStatus = self.PARSER_STATE_SYNC_CHECK
        elif self.parserStatus == self.PARSER_STATE_SYNC_CHECK:
            if buffer_val == self.PARSER_SYNC_BYTE:
                self.parserStatus = self.PARSER_STATE_PAYLOAD_LENGTH
            else:
                self.parserStatus = self.PARSER_STATE_SYNC
        elif self.parserStatus == self.PARSER_STATE_PAYLOAD_LENGTH:
            self.payloadLength = buffer_val
            self.payloadBytesReceived = 0
            self.payloadSum = 0
            self.parserStatus = self.PARSER_STATE_PAYLOAD
        elif self.parserStatus == self.PARSER_STATE_PAYLOAD:
            self.payload[self.payloadBytesReceived] = buffer_val
            self.payloadBytesReceived += 1
            self.payloadSum += buffer_val
            if self.payloadBytesReceived < self.payloadLength:
                return 0
            self.parserStatus = self.PARSER_STATE_CHKSUM
        elif self.parserStatus == self.PARSER_STATE_CHKSUM:
            self.checksum = buffer_val
            self.parserStatus = self.PARSER_STATE_SYNC
            if self.checksum != ((self.payloadSum ^ 0xFFFFFFFF) & 0xFF):
                return self.PST_PACKET_CHECKSUM_FAILED
            else:
                self.parsePacketPayload()
                return self.PST_PACKET_PARSED_SUCCESS
        return 0

    def parsePacketPayload(self):
        i = 0
        while i < self.payloadLength:
            # 跳过扩展码
            while i < self.payloadLength and self.payload[i] == self.PARSER_EXCODE_BYTE:
                i += 1
            if i >= self.payloadLength:
                break
                
            code = self.payload[i] & 0xFF
            i += 1
            
            if code > self.MULTI_BYTE_CODE_THRESHOLD:
                if i < self.payloadLength:
                    valueBytesLength = self.payload[i] & 0xFF
                    i += 1
                else:
                    break
            else:
                valueBytesLength = 1

            if code == self.PARSER_CODE_RAW:
                if valueBytesLength == self.RAW_DATA_BYTE_LENGTH and i + 1 < self.payloadLength:
                    rawWaveData = (self.payload[i] << 8) | (self.payload[i + 1] & 0xFF)
                    if rawWaveData > 32768:
                        rawWaveData -= 65536
                    
                    # 记录开始时间（仅在第一次收到数据时）
                    if self.start_time is None:
                        self.start_time = time.time()
                        
                    self.raw_data.append(rawWaveData)
                    # 修改：保留5000个点（20秒 @ 250Hz），以便进行动态SNR计算
                    if len(self.raw_data) > 5000:
                        self.raw_data.pop(0)
                    self.all_raw_data.append(rawWaveData)
                    
                    # 只有收到 RAW 数据包才增加计数，这是计算采样率的基础
                    self.packet_count += 1
                    
                i += valueBytesLength
            elif code == self.PARSER_CODE_POOR_SIGNAL:
                if i < self.payloadLength:
                    signal_val = self.payload[i] & 0xFF
                    # 可以在这里处理信号质量，但为了性能暂不通过队列发送
                i += valueBytesLength
            else:
                i += valueBytesLength

        self.parserStatus = self.PARSER_STATE_SYNC

class TGAMReader:
    def __init__(self, port, baudrate=57600, queue_size=5000):
        self.port = port
        self.baudrate = baudrate
        self.ser = None
        self.parser = Parser()
        self.running = False
        self.thread = None
        self.data_queue = queue.Queue(maxsize=queue_size)
        
        # 统计相关变量
        self.snr_value = 0
        self.snr_good = False
        self.is_calibrating = False  # 标记是否正在校准中
        
        # 动态SNR监测变量
        self.blink_threshold = None  # 初始测试后设置
        self.blink_max_limit = None  # 动态监测的上限，用于过滤伪影
        self.last_dynamic_snr_time = time.time()
        
        # 丢包率计算专用变量
        self.last_stats_time = time.time()
        self.last_packet_count = 0
        self.current_packet_loss_rate = 0.0
        self.real_sample_rate = 0.0

        # [新增] 噪声监测变量
        self.current_noise_level = 0.0 # 当前包络均值
        self.noise_high_start_time = None # 记录噪声开始变高的时间
        self.noise_too_high_confirmed = False # 是否确认噪声过高（持续5秒）

    def start(self):
        try:
            self.ser = serial.Serial(self.port, self.baudrate, timeout=0.1)
            print(f"Connected to {self.port} at {self.baudrate} baud")
            self.running = True
            self.thread = threading.Thread(target=self.read_data)
            self.thread.daemon = True
            self.thread.start()
            return True
        except Exception as e:
            print(f"Error opening serial port: {e}")
            return False

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=1)
        if self.ser and self.ser.is_open:
            self.ser.close()
        print("Stopped reading data")

    def read_data(self):
        buffer = bytearray()
        while self.running:
            try:
                if self.ser and self.ser.in_waiting > 0:
                    data = self.ser.read(self.ser.in_waiting)
                    buffer.extend(data)
                    for byte in buffer:
                        result = self.parser.parseByte(byte)
                        if result == self.parser.PST_PACKET_PARSED_SUCCESS:
                            if self.parser.raw_data:
                                try:
                                    pass 
                                except queue.Full:
                                    pass
                    buffer = bytearray()
                else:
                    time.sleep(0.005) # 避免空转占用CPU
            except Exception as e:
                print(f"Error reading data: {e}")
                time.sleep(0.001)

    def get_raw_data(self):
        return list(self.parser.raw_data)

    def get_all_raw_data(self):
        return self.parser.all_raw_data

    def get_start_time(self):
        return self.parser.start_time

    def update_and_get_stats(self):
        """
        在主线程调用此函数来更新和获取统计信息。
        """
        current_time = time.time()
        time_diff = current_time - self.last_stats_time
        
        # 每1秒更新一次统计数据
        if time_diff >= 1.0:
            current_count = self.parser.packet_count
            packets_received = current_count - self.last_packet_count
            
            # 1. 计算实际采样率 (Packets per second)
            self.real_sample_rate = packets_received / time_diff
            
            # 2. 计算丢包率
            expected_packets = 250 * time_diff
            
            if expected_packets > 0:
                loss_ratio = (expected_packets - packets_received) / expected_packets
                self.current_packet_loss_rate = max(0.0, loss_ratio * 100)
            
            # 更新状态
            self.last_stats_time = current_time
            self.last_packet_count = current_count
            
        return self.current_packet_loss_rate, self.real_sample_rate

def animate(i, reader, ax1, ax2, line, bars, text_labels, stats_text):
    data = reader.get_raw_data()
    sample_rate = 250.0
    
    # 获取并更新统计数据（丢包率等）
    loss_rate, real_fps = reader.update_and_get_stats()
    if real_fps > 250:
        real_fps = 250.0

    # --- [新增] 实时噪声监测 (每0.2秒计算一次，避免过于频繁) ---
    if i % 3 == 0 and len(data) > 500:
        # 取最近2秒的数据计算包络
        recent_data = np.array(data[-500:]) 
        try:
            # 计算包络均值
            env = calculate_envelope(recent_data, sample_rate)
            avg_env = np.mean(env)
            reader.current_noise_level = avg_env
            
            # 逻辑：如果大于100uV，开始计时
            if avg_env > 100:
                if reader.noise_high_start_time is None:
                    reader.noise_high_start_time = time.time()
                elif time.time() - reader.noise_high_start_time >= 5.0:
                    # 连续超过5秒
                    reader.noise_too_high_confirmed = True
            else:
                # 恢复正常
                reader.noise_high_start_time = None
                reader.noise_too_high_confirmed = False
                
        except Exception as e:
            print(f"Noise check error: {e}")
    # ----------------------------------------------------

    # --- 动态 SNR 监测逻辑 ---
    # 只有在噪声正常且已设置阈值时才运行
    current_time = time.time()
    if not reader.noise_too_high_confirmed and reader.blink_threshold is not None and (current_time - reader.last_dynamic_snr_time) >= 20.0:
        if len(data) >= 3000: 
            window_data = np.array(data[-3000:])
            new_snr = (calculate_dynamic_snr(window_data, reader.blink_threshold, 250.0, reader.blink_max_limit))/2
            
            if new_snr > 0:
                reader.snr_value = new_snr
                reader.snr_good = new_snr > 1.5
                print(f"[Dynamic Monitor] Updated SNR: {new_snr:.2f}")
            else:
                print("[Dynamic Monitor] No valid blinks detected.")
                
        reader.last_dynamic_snr_time = current_time
    # -----------------------

    if data:
        display_seconds = 10
        display_samples = int(display_seconds * sample_rate)
        
        display_data = data[-display_samples:] if len(data) >= display_samples else data
        time_axis = np.arange(len(display_data)) / sample_rate
        
        ax1.set_xlim(0, display_seconds)
        
        if len(display_data) < display_samples:
            full_data = np.full(display_samples, np.nan)
            full_data[-len(display_data):] = display_data
            line.set_data(np.arange(display_samples) / sample_rate, full_data)
        else:
            line.set_data(time_axis, display_data)
        
        # 自动调整纵轴
        if i % 10 == 0 and display_data:
            min_val = np.nanmin(display_data)
            max_val = np.nanmax(display_data)
            if reader.blink_threshold is not None:
                max_val = max(max_val, reader.blink_threshold)
            ax1.set_ylim(min_val - 50, max_val + 50)
        
        # --- 设置背景颜色 (优先级：校准中 > 噪声过高 > SNR状态) ---
        if i % 5 == 0: 
            if reader.is_calibrating:
                ax1.set_facecolor('#FFFFCC') # 浅黄色 (校准中)
            elif reader.noise_too_high_confirmed:
                ax1.set_facecolor('#FFCCCC') # 浅红色 (噪声过高警告)
            elif reader.snr_good:
                ax1.set_facecolor('#e6ffe6') # 浅绿色 (SNR良好)
            else:
                ax1.set_facecolor('#ffe6e6') # 浅粉色 (SNR一般)
        
        # 更新统计文本
        if i % 5 == 0:
            eeg_mean = np.nanmean(display_data)
            eeg_std = np.nanstd(display_data)
            total_packets = reader.parser.packet_count
            
            start_t = reader.get_start_time()
            total_duration = (time.time() - start_t) if start_t else 0
            
            if reader.is_calibrating:
                snr_status = " (CALIBRATING...)"
            elif reader.noise_too_high_confirmed:
                snr_status = " (NOISE TOO HIGH!)"
            else:
                snr_status = " (Dynamic)" if reader.blink_threshold else " (Static)"
            
            thresh_text = f" | Thresh: {reader.blink_threshold:.0f}" if reader.blink_threshold else ""
            
            # 格式化噪声显示
            noise_str = f"{reader.current_noise_level:.1f}"
            if reader.current_noise_level > 100:
                noise_str += " (!)"

            stats_text.set_text(
                f"Mean: {eeg_mean:.2f} μV\n"
                f"Std: {eeg_std:.2f} μV\n"
                f"Noise Level: {noise_str} μV\n"  # 新增噪声显示
                f"SNR: {reader.snr_value:.2f}{snr_status}{thresh_text}\n"
                f"Total Packets: {total_packets}\n"
                f"Time: {total_duration:.1f} s\n"
                f"Real Rate: {real_fps:.1f} Hz\n"
                f"Loss Rate: {loss_rate:.1f}%"
            )
        
        # 频带功率计算
        if i % 20 == 0:
            band_powers = extract_all_bands(np.array(data), sample_rate, window_sec=5, relative=True)
            powers = list(band_powers.values())
            
            for bar, power, text in zip(bars, powers, text_labels):
                bar.set_height(power)
                text.set_text(f'{power:.1f}%')
                text.set_y(power + 1)
            
            ax2.set_ylim(0, 100)

    return [line] + list(bars) + text_labels + [stats_text]

# --- 辅助计算函数 ---
def calculate_band_power(data, sf, band, window_sec=None, relative=False):
    if window_sec is not None:
        nperseg = int(window_sec * sf)
        if nperseg > len(data): nperseg = len(data)
    else:
        nperseg = data.shape[0]
    
    if nperseg == 0: return 0

    f, Pxx = signal.welch(data, sf, nperseg=nperseg)
    
    if band[1] == 100:
        idx_band = np.logical_and(f >= band[0], f <= band[1])
    else:
        idx_band = np.logical_and(f >= band[0], f < band[1])
    band_power = np.sum(Pxx[idx_band])
    
    if relative:
        idx_total = np.logical_and(f >= 0.5, f <= 100)
        total_power = np.sum(Pxx[idx_total])
        if total_power > 0:
            band_power = (band_power / total_power) * 100
        else:
            band_power = 0
            
    return band_power

def extract_all_bands(data, sf, window_sec=None, relative=False):
    band_powers = {}
    for band_name, band_range in eeg_bands.items():
        band_powers[band_name] = calculate_band_power(data, sf, band_range, window_sec, relative)
    return band_powers

def calculate_envelope(data, sf, cutoff=10):
    analytic_signal = signal.hilbert(data)
    envelope = np.abs(analytic_signal)
    b, a = signal.butter(4, cutoff/(sf/2), 'low')
    envelope_smoothed = signal.filtfilt(b, a, envelope)
    return envelope_smoothed

def calculate_blink_snr(rest_data, blink_data, sf):
    try:
        rest_envelope = calculate_envelope(rest_data, sf)
        envelope_mean = np.mean(rest_envelope)
        blink_envelope = calculate_envelope(blink_data, sf)
        
        peaks, _ = signal.find_peaks(blink_envelope, height=envelope_mean*1.5, distance=int(sf*0.5))
        
        min_peak_val = 0
        if len(peaks) >= 3:
            peak_values = blink_envelope[peaks]
            top_3_indices = np.argsort(peak_values)[-3:]
            top_3_values = peak_values[top_3_indices]
            min_peak_val = np.min(top_3_values)
            snr = min_peak_val / envelope_mean if envelope_mean > 0 else 0
        else:
            print(f"Warning: Only found {len(peaks)} peaks during calibration")
            if len(peaks) > 0:
                 min_peak_val = np.max(blink_envelope[peaks])
                 snr = min_peak_val / envelope_mean if envelope_mean > 0 else 0
            else:
                 snr = 0
                 
        return snr/2, min_peak_val
    except Exception as e:
        print(f"Error calculating SNR: {e}")
        return 0, 0

def calculate_dynamic_snr(data, threshold, sf, max_limit=None):
    try:
        envelope = calculate_envelope(data, sf)
        peaks, _ = signal.find_peaks(envelope, height=threshold, distance=int(sf*0.5))
        
        if len(peaks) < 1:
            return 0 
            
        peak_values_all = envelope[peaks]
        
        if max_limit is not None:
            valid_mask = peak_values_all < max_limit
            peak_values = peak_values_all[valid_mask]
            if len(peak_values) == 0:
                return 0
        else:
            peak_values = peak_values_all
        
        if len(peak_values) >= 3:
            top_3_indices = np.argsort(peak_values)[-3:]
            top_3_values = peak_values[top_3_indices]
            signal_power = np.min(top_3_values)
        else:
            signal_power = np.mean(peak_values)

        noise_mask = envelope < threshold
        if np.sum(noise_mask) == 0:
            return 0 
            
        noise_envelope = envelope[noise_mask]
        noise_floor = np.mean(noise_envelope)
        
        if noise_floor == 0: return 0
        
        return signal_power / noise_floor
        
    except Exception as e:
        print(f"Error in dynamic SNR: {e}")
        return 0

def start_snr_test(reader, ax1, stats_text):
    """在独立线程中运行，避免阻塞UI"""
    
    # [新增] 检查噪声水平，如果过高则不启动
    if reader.noise_too_high_confirmed:
        print("\n[ERROR] Cannot start SNR Test: Noise level is too high (>100uV).")
        print("Please adjust the headset or check for interference.")
        return

    reader.is_calibrating = True
    
    print("\n--- Starting SNR Test ---")
    
    print("Please open your eyes and rest for 5 seconds...")
    time.sleep(0.5) 
    
    rest_data = []
    start_t = time.time()
    while time.time() - start_t < 5:
        # 如果在测试过程中噪声突然变大，也可以选择中止，这里暂时只做前置检查
        time.sleep(0.1)
    
    time.sleep(5) 
    all_current = list(reader.parser.raw_data)
    rest_data = all_current[-int(5*250):]
    
    print("Please blink 3 times in the next 10 seconds...")
    time.sleep(10)
    
    all_current_blink = list(reader.parser.raw_data)
    blink_data = all_current_blink[-int(10*250):]
    
    snr, min_peak_val = calculate_blink_snr(np.array(rest_data), np.array(blink_data), 250.0)
    print(f"\nSNR Test completed, SNR value: {snr:.2f}")
    print(f"Blink Peak Min Value: {min_peak_val:.2f}")
    
    reader.snr_value = snr
    reader.snr_good = snr > 1.5
    
    if min_peak_val > 0:
        reader.blink_threshold = min_peak_val * (2/3)
        reader.blink_max_limit = min_peak_val * 1.5
        reader.last_dynamic_snr_time = time.time()
        print(f"Dynamic Threshold set to: {reader.blink_threshold:.2f}")
        print(f"Artifact Limit set to: {reader.blink_max_limit:.2f} (Active)")
    else:
        print("Could not set dynamic threshold (Peak too low).")
    
    reader.is_calibrating = False
    return snr

def save_edf(data, sample_rate, start_time, file_path):
    try:
        ch_names = ['EEG']
        ch_types = ['eeg']
        info = mne.create_info(ch_names=ch_names, sfreq=sample_rate, ch_types=ch_types)
        data_array = np.array(data, dtype=np.float64)
        data_array = data_array / 1000  # uV to mV
        data_array = data_array.reshape(1, -1)
        raw = mne.io.RawArray(data_array, info)
        if start_time:
            raw.set_meas_date(start_time)
        raw.export(file_path, fmt='edf', overwrite=True)
        print(f"Data saved successfully to {file_path}")
        return True
    except Exception as e:
        print(f"Error saving EDF file: {e}")
        return False

def main():
    print("TGAM EEG Data Parser")
    port = input("Enter serial port (e.g., COM3): ")
    baudrate = input("Enter baud rate (default 57600): ")
    baudrate = int(baudrate) if baudrate else 57600
    save_path = input("Enter save path for EDF file (default: data.edf): ")
    save_path = save_path if save_path else "data.edf"

    reader = TGAMReader(port, baudrate)
    if not reader.start():
        return

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 10), sharex=False, gridspec_kw={'height_ratios': [3, 2]})
    
    # 1. SNR 按钮
    ax_button = plt.axes([0.81, 0.01, 0.1, 0.05])
    btn_snr = Button(ax_button, 'SNR Test')
    
    # 2. 保存退出按钮
    ax_save = plt.axes([0.65, 0.01, 0.15, 0.05])
    btn_save = Button(ax_save, 'Save & Exit')
    
    line, = ax1.plot([], [], '-b', lw=1, alpha=0.8)
    
    ax1.set_title('TGAM Raw EEG Data (Real-time)')
    ax1.set_xlabel('Time (s)')
    ax1.set_ylabel('Amplitude (μV)')
    ax1.grid(True, alpha=0.3)
    ax1.legend(loc='upper right')
    
    stats_text = ax1.text(0.02, 0.95, '', transform=ax1.transAxes, 
                         verticalalignment='top', bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))
    
    initial_bands = list(eeg_bands.keys())
    bars = ax2.bar(initial_bands, [0]*5, color=['r', 'g', 'b', 'y', 'm'])
    ax2.set_title('EEG Band Powers (Real-time)')
    ax2.set_ylabel('Relative Power (%)')
    ax2.set_ylim(0, 100)
    ax2.grid(True, alpha=0.3)
    
    text_labels = []
    for bar in bars:
        text = ax2.text(bar.get_x() + bar.get_width()/2, 0, '0.00%', ha='center', va='bottom', fontsize=10)
        text_labels.append(text)
    
    # 回调函数
    def on_snr_test(event):
        # [新增] 按钮点击时的即时检查
        if reader.noise_too_high_confirmed:
            print("Cannot start test: Noise level too high (Background is RED).")
            return
            
        # 使用线程运行，防止卡死
        t = threading.Thread(target=start_snr_test, args=(reader, ax1, stats_text))
        t.daemon = True
        t.start()
        
    def on_save_exit(event):
        print("\nUser requested save & exit...")
        plt.close(fig)

    btn_snr.on_clicked(on_snr_test)
    btn_save.on_clicked(on_save_exit)

    ani = animation.FuncAnimation(fig, animate, fargs=(reader, ax1, ax2, line, bars, text_labels, stats_text), 
                                  interval=75, blit=False)

    try:
        plt.show()
    except KeyboardInterrupt:
        pass
    finally:
        print("--- Closing application ---")
        reader.stop()
        
        all_data = reader.get_all_raw_data()
        start_time = reader.get_start_time()
        
        if all_data:
            print(f"Buffer size: {len(all_data)}")
            save_edf(all_data, 250, start_time, save_path)
        else:
            print("No data collected to save.")

if __name__ == "__main__":
    main()