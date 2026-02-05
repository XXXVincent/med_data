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
    EEG_DEBUG_ONE_BYTE_LENGTH = 5
    EEG_DEBUG_TWO_BYTE_LENGTH = 3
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
        self.raw_data = []  # 用于实时绘图的数据（最近2500个，约10秒）
        self.all_raw_data = []  # 用于保存的所有原始数据
        self.start_time = None  # 开始时间戳
        self.end_time = None  # 结束时间戳
        self.sample_rate = 250  # 默认采样率，后续会根据实际数据计算
        self.packet_count = 0  # 串口数据包计数器
        self.last_packet_count = 0  # 上次统计时的数据包计数
        self.ten_second_packets = 0  # 10秒内接收到的数据包数量
        self.last_calculation_time = None  # 上次计算丢包率的时间
        self.packet_loss_rate = 0.0  # 当前丢包率（百分比）
        self.total_duration = 0.0  # 数据读取的总时长（秒）
        self.total_valid_packet_num = 0
        self.total_packet_num = 0
        self.total_invalid_packet_num = 0

    def parseByte(self, buffer):
        # 移除不必要的位运算，提高速度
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
                # 校验和错误，静默忽略
                self.total_invalid_packet_num += 1            

                return self.PST_PACKET_CHECKSUM_FAILED
            else:
                self.total_valid_packet_num +=1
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
                
            # 获取代码
            code = self.payload[i] & 0xFF
            i += 1
            
            # 获取值的字节长度
            if code > self.MULTI_BYTE_CODE_THRESHOLD:
                if i < self.payloadLength:
                    valueBytesLength = self.payload[i] & 0xFF
                    i += 1
                else:
                    break
            else:
                valueBytesLength = 1

            # 处理原始数据
            if code == self.PARSER_CODE_RAW:
                if valueBytesLength == self.RAW_DATA_BYTE_LENGTH and i + 1 < self.payloadLength:
                    # 直接计算原始数据，避免调用函数
                    # TGAM传感器输出的原始EEG数据单位为微伏（μV）
                    rawWaveData = (self.payload[i] << 8) | (self.payload[i + 1] & 0xFF)
                    if rawWaveData > 32768:
                        rawWaveData -= 65536
                    # 记录开始时间
                    if self.start_time is None:
                        self.start_time = time.time()
                    # 添加到实时绘图数据 - 保持至少10秒的数据（250Hz * 10s = 2500个样本）
                    self.raw_data.append(rawWaveData)
                    if len(self.raw_data) > 2500:  # 保留10秒数据
                        self.raw_data.pop(0)
                    # 添加到所有原始数据
                    self.all_raw_data.append(rawWaveData)
                i += valueBytesLength
            # 处理信号质量
            elif code == self.PARSER_CODE_POOR_SIGNAL:
                if i < self.payloadLength:
                    signal = self.payload[i] & 0xFF
                    # 将POOR_SIGNAL也保存到原始数据中
                    self.all_raw_data.append(signal)
                i += valueBytesLength
            # 跳过其他类型的数据，减少处理时间
            else:
                i += valueBytesLength

        # 重置解析器状态并增加数据包计数
        self.parserStatus = self.PARSER_STATE_SYNC
        self.packet_count += 1
        
        # 实时计算丢包率
        current_time = time.time()
        if self.start_time is not None:
            # 初始化上次计算时间
            if self.last_calculation_time is None:
                self.last_calculation_time = self.start_time
            
            # 每1秒计算一次丢包率
            if current_time - self.last_calculation_time >= 1.0:
                # 计算实际接收到的数据包数量
                actual_packets = self.packet_count - self.last_packet_count
                # 计算理论上应该接收到的数据包数量（基于250Hz采样率）
                expected_packets = int((current_time - self.last_calculation_time) * 250)
                
                # 计算丢包率
                if expected_packets > 0:
                    self.packet_loss_rate = (self.total_invalid_packet_num/ (self.total_valid_packet_num+self.total_invalid_packet_num)) * 100
                    # 确保丢包率非负
                    if self.packet_loss_rate < 0:
                        self.packet_loss_rate = 0.0
                else:
                    self.packet_loss_rate = 0.0
                
                # 更新统计信息
                self.last_packet_count = self.packet_count
                self.last_calculation_time = current_time
                
                # 更新总时长
                self.total_duration = current_time - self.start_time

    def getRawWaveValue(self, highOrderByte, lowOrderByte):
        hi = int(highOrderByte)
        lo = int(lowOrderByte) & 0xFF
        value = (hi << 8) | lo
        return value

class TGAMReader:
    def __init__(self, port, baudrate=57600, queue_size=1000):
        self.port = port
        self.baudrate = baudrate
        self.ser = None
        self.parser = Parser()
        self.running = False
        self.thread = None
        # 数据队列，用于在读取线程和主线程之间传递数据
        self.data_queue = queue.Queue(maxsize=queue_size)
        # 性能监控变量
        self.start_time = time.time()
        self.total_packets = 0
        self.total_data_points = 0
        # SNR值
        self.snr_value = 0
        # SNR状态标志
        self.snr_good = False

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
                    # 批量读取所有可用数据，使用大缓冲区
                    data = self.ser.read(self.ser.in_waiting)
                    buffer.extend(data)
                    
                    # 处理缓冲区中的数据
                    # 直接遍历buffer，避免额外的索引操作
                    for byte in buffer:
                        result = self.parser.parseByte(byte)
                        # 当解析成功一个数据包时，检查是否有新的原始数据
                        if result == self.parser.PST_PACKET_PARSED_SUCCESS:
                            # 如果有新的原始数据，将其放入队列
                            if self.parser.raw_data:
                                try:
                                    # 尝试将最新的原始数据放入队列
                                    # 使用非阻塞方式，避免队列满时阻塞读取线程
                                    self.data_queue.put(self.parser.raw_data.copy(), block=False)
                                except queue.Full:
                                    # 队列满时，忽略此次数据，继续读取
                                    pass
                    # 清空已处理的缓冲区
                    buffer = bytearray()
            except Exception as e:
                print(f"Error reading data: {e}")
                time.sleep(0.001)

    def get_raw_data(self):
        """从队列中获取原始数据"""
        # 首先尝试从队列中获取最新的数据
        raw_data = self.parser.raw_data
        try:
            # 非阻塞方式从队列中获取数据
            while not self.data_queue.empty():
                # 获取队列中的最新数据
                raw_data = self.data_queue.get(block=False)
                # 清空队列，只保留最新的数据
                while not self.data_queue.empty():
                    try:
                        self.data_queue.get(block=False)
                    except queue.Empty:
                        break
        except queue.Empty:
            # 队列为空时，返回parser中的数据
            pass
        return raw_data

    def get_packet_count(self):
        return self.parser.packet_count
    
    def get_five_second_packets(self):
        return self.parser.five_second_packets

    def get_all_raw_data(self):
        return self.parser.all_raw_data

    def get_sample_rate(self):
        return self.parser.sample_rate

    def get_start_time(self):
        return self.parser.start_time

    def get_end_time(self):
        return self.parser.end_time

    def get_packet_loss_rate(self):
        """获取当前丢包率"""
        return self.parser.packet_loss_rate

    def get_total_duration(self):
        """获取数据读取的总时长"""
        return self.parser.total_duration

    def calculate_actual_sample_rate(self):
        """根据实际采集的数据量和时间计算采样率"""
        start_time = self.parser.start_time
        end_time = self.parser.end_time
        data_length = len(self.parser.all_raw_data)
        
        if start_time and end_time and data_length > 0:
            duration = end_time - start_time
            if duration > 0:
                actual_rate = data_length / duration
                print(f"Calculated actual sample rate: {actual_rate:.2f} Hz")
                return actual_rate
        return self.parser.sample_rate

    def print_performance_stats(self):
        """打印性能统计信息"""
        current_time = time.time()
        elapsed = current_time - self.start_time
        packet_count = self.parser.packet_count
        data_points = len(self.parser.all_raw_data)
        
        if elapsed > 0:
            packets_per_second = packet_count / elapsed
            data_points_per_second = data_points / elapsed
            print(f"Performance Stats:")
            print(f"Elapsed time: {elapsed:.2f} seconds")
            print(f"Total packets: {packet_count}")
            print(f"Packets per second: {packets_per_second:.2f}")
            print(f"Total data points: {data_points}")
            print(f"Data points per second: {data_points_per_second:.2f}")

def animate(i, reader, ax1, ax2, line, bars, text_labels, stats_text):
    data = reader.get_raw_data()
    if data:
        # 打印最新的EEG数据值，每20次动画更新打印一次（约1秒）
        if i % 10 == 0:
            # 计算实际采样率
            sample_rate = 250.0
            # 获取最新的EEG值
            latest_eeg_value = data[-1]
            # 计算当前时间点（相对于开始）
            current_time = len(data) / sample_rate
            print(f"[Time: {current_time:.2f}s] Latest EEG Value: {latest_eeg_value:.2f} μV")
        # 计算实际采样率
        sample_rate = 250.0  # 使用估算的采样率，实际运行时可调整
        
        # 更新原始数据图 - 使用秒作为横轴，固定显示10秒
        display_seconds = 10
        display_samples = int(display_seconds * sample_rate)
        
        # 确保数据长度至少为显示样本数
        display_data = data[-display_samples:] if len(data) >= display_samples else data
        
        # 创建固定10秒的时间轴
        time = np.arange(len(display_data)) / sample_rate
        
        # 设置固定的10秒x轴范围
        ax1.set_xlim(0, display_seconds)
        
        # 如果数据不足10秒，将曲线向右对齐
        if len(display_data) < display_samples:
            # 创建10秒的数据数组，前面填充nan值
            full_data = np.full(display_samples, np.nan)
            full_data[-len(display_data):] = display_data
            line.set_data(np.arange(display_samples) / sample_rate, full_data)
        else:
            # 数据足够，直接显示最近10秒
            line.set_data(time, display_data)
        
        # 每10秒自动调整纵轴范围（每200次动画更新，每次更新间隔50ms）
        if i % 50 == 0:
            # 计算最近10秒数据的最小值和最大值
            if display_data:
                min_val = np.nanmin(display_data)
                max_val = np.nanmax(display_data)
                # 设置纵轴范围，添加50μV的边距
                ax1.set_ylim(min_val - 50, max_val + 50)
        
        # 每100次动画更新检查并设置背景颜色
        if i % 10 == 0:
            # 获取SNR状态标志
            snr_good = getattr(reader, 'snr_good', False)
            # 设置背景颜色
            if snr_good:
                # SNR大于4.5，背景为绿色
                ax1.set_facecolor('#e6ffe6')  # 浅绿
            else:
                # SNR小于等于4.5，背景为红色
                ax1.set_facecolor('#ffe6e6')  # 浅红
        
        # 每10秒计算一次统计指标（每200次动画更新，每次更新间隔50ms）
        if i % 10 == 0:
            # 计算EEG数据的统计量（使用最近10秒的数据）
            eeg_mean = np.nanmean(display_data)
            eeg_std = np.nanstd(display_data)
            
            # 获取SNR值
            snr_value = getattr(reader, 'snr_value', 0)
            
            # 计算10秒内数据接收数量
            current_packet_count = reader.get_packet_count()
            ten_second_packets = current_packet_count - reader.parser.last_packet_count
            reader.parser.last_packet_count = current_packet_count
            
            # 从Parser获取实时丢包率
            packet_loss_rate = reader.get_packet_loss_rate()
            
            # 更新统计量文本，添加数据范围信息和新的统计指标
            total_packets = reader.get_packet_count()
            total_duration = reader.get_total_duration()
            stats_text.set_text(f"Mean: {eeg_mean:.2f} μV\n" \
                               f"Std: {eeg_std:.2f} μV\n" \
                               f"SNR: {snr_value:.2f}\n" \
                               f"Total Packets: {total_packets}\n" \
                               f"Total Duration: {total_duration:.2f} s\n" \
                               f"Packet loss: {packet_loss_rate:.1f}%")
        
        # 每100次动画更新计算一次频带功率（约5秒）
        if i % 10 == 0:
            # 计算频带功率
            window_sec = 2  # 使用2秒窗口进行实时计算
            band_powers = extract_all_bands(np.array(data), sample_rate, window_sec, relative=True)
            
            # 更新频带功率图
            bands = list(band_powers.keys())
            powers = list(band_powers.values())
            colors = ['r', 'g', 'b', 'y', 'm']
            
            # 更新柱状图和数值标签
            for bar, power, text in zip(bars, powers, text_labels):
                bar.set_height(power)
                text.set_text(f'{power:.2f}%')  # 显示为百分比
                text.set_y(power + 1)  # 调整文本位置，适应百分比刻度
            
            ax2.set_ylim(0, min(100, max(powers) * 1.2) if max(powers) > 0 else 100)  # 设置y轴上限为100%
    return [line] + list(bars) + text_labels + [stats_text]

def calculate_band_power(data, sf, band, window_sec=None, relative=False):
    """从EEG数据中计算指定频带的功率
    
    参数:
        data: numpy数组，包含EEG数据
        sf: float，采样率
        band: tuple，频带范围 (low, high)
        window_sec: float，分析窗口大小（秒）
        relative: bool，是否返回相对功率
    
    返回:
        float，指定频带的功率
    """
    # 计算功率谱密度
    if window_sec is not None:
        nperseg = int(window_sec * sf)
    else:
        nperseg = data.shape[0]  # 使用全部数据
    
    # 使用Welch方法计算功率谱
    f, Pxx = signal.welch(data, sf, nperseg=nperseg)
    
    # 提取指定频带的功率 - 使用总和计算总功率
    # 对于gamma频带使用闭区间，其他频带使用左闭右开区间，避免边界重叠
    if band[1] == 100:  # gamma频带，包含上限
        idx_band = np.logical_and(f >= band[0], f <= band[1])
    else:  # 其他频带，使用左闭右开区间
        idx_band = np.logical_and(f >= band[0], f < band[1])
    band_power = np.sum(Pxx[idx_band])
    
    # 如果是相对功率，计算总功率并归一化，转换为百分比
    # 总功率统计从0.5到100Hz的全部数值
    if relative:
        idx_total = np.logical_and(f >= 0.5, f <= 100)
        total_power = np.sum(Pxx[idx_total])
        band_power = (band_power / total_power) * 100  # 转换为百分比
    
    return band_power

def extract_all_bands(data, sf, window_sec=None, relative=False):
    """从EEG数据中提取所有频带的功率
    
    参数:
        data: numpy数组，包含EEG数据
        sf: float，采样率
        window_sec: float，分析窗口大小（秒）
        relative: bool，是否返回相对功率
    
    返回:
        dict，包含各频带功率
    """
    band_powers = {}
    for band_name, band_range in eeg_bands.items():
        band_powers[band_name] = calculate_band_power(data, sf, band_range, window_sec, relative)
    return band_powers

def calculate_envelope(data, sf, cutoff=10):
    """计算信号的包络
    
    参数:
        data: numpy数组，包含EEG数据
        sf: float，采样率
        cutoff: float，低通滤波器截止频率
    
    返回:
        numpy数组，信号的包络
    """
    # 计算希尔伯特变换
    analytic_signal = signal.hilbert(data)
    # 计算包络（解析信号的幅度）
    envelope = np.abs(analytic_signal)
    
    # 应用低通滤波器，平滑包络
    b, a = signal.butter(4, cutoff/(sf/2), 'low')
    envelope_smoothed = signal.filtfilt(b, a, envelope)
    
    return envelope_smoothed

def calculate_blink_snr(rest_data, blink_data, sf):
    """基于休息数据和眨眼数据计算SNR
    
    参数:
        rest_data: numpy数组，休息期间的EEG数据
        blink_data: numpy数组，眨眼期间的EEG数据
        sf: float，采样率
    
    返回:
        float，SNR值（比值）
    """
    try:
        # 计算休息数据的包络均值
        rest_envelope = calculate_envelope(rest_data, sf)
        envelope_mean = np.mean(rest_envelope)
        
        # 计算眨眼数据的包络
        blink_envelope = calculate_envelope(blink_data, sf)
        
        # 寻找眨眼峰值
        # 使用峰值检测
        peaks, _ = signal.find_peaks(blink_envelope, height=envelope_mean*1.5, distance=int(sf*0.5))
        
        if len(peaks) >= 3:
            # 取前3个峰值
            peak_values = blink_envelope[peaks[:3]]
            # 计算最小峰值
            min_peak = np.min(peak_values)
            
            # 计算SNR（直接返回比值）
            if envelope_mean > 0:
                snr = min_peak / envelope_mean
            else:
                snr = 0
        else:
            print(f"Error: Only found {len(peaks)} peaks, need at least 3")
            snr = 0
        
        return snr
    except Exception as e:
        print(f"Error calculating blink SNR: {e}")
        return 0

def start_snr_test(reader, ax1, stats_text):
    """Start SNR test
    
    Parameters:
        reader: TGAMReader object
        ax1: Axis object for raw data plot
        stats_text: Text object for statistics information
    """
    print("\n--- Starting SNR Test ---")
    print("Please open your eyes and rest for 5 seconds...")
    stats_text.set_text("Please open your eyes and rest for 5 seconds...")
    # Force redraw to show the message
    plt.draw()
    plt.pause(0.1)
    
    # Wait for 5 seconds, collect rest data
    rest_data = []
    start_time = time.time()
    while time.time() - start_time < 5:
        rest_data.extend(reader.get_raw_data())
        time.sleep(0.01)
    
    print("\nPlease blink 3 times in the next 10 seconds...")
    stats_text.set_text("Please blink 3 times in the next 10 seconds...")
    # Force redraw to show the message
    plt.draw()
    plt.pause(0.1)
    
    # Wait for 10 seconds, collect blink data
    blink_data = []
    start_time = time.time()
    while time.time() - start_time < 10:
        blink_data.extend(reader.get_raw_data())
        time.sleep(0.01)
    
    # Calculate SNR
    sample_rate = 250.0  # Use estimated sample rate
    snr = calculate_blink_snr(np.array(rest_data), np.array(blink_data), sample_rate)
    
    print(f"\nSNR Test completed, SNR value: {snr:.2f}")
    # Store SNR value in the reader object for later use
    reader.snr_value = snr
    # Set SNR good flag based on threshold
    reader.snr_good = snr > 1.5
    # Force redraw to show the result
    plt.draw()
    plt.pause(0.1)
    
    return snr

def visualize_combined(raw_data, sample_rate, band_powers, title="Combined EEG Data"):
    """将原始EEG数据和频带功率同时绘制到一张图上
    
    参数:
        raw_data: numpy数组，包含原始EEG数据
        sample_rate: float，采样率
        band_powers: dict，包含各频带功率
        title: str，图表标题
    """
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 10), sharex=False, gridspec_kw={'height_ratios': [3, 2]})
    
    # 绘制原始EEG数据
    time = np.arange(len(raw_data)) / sample_rate
    ax1.plot(time[-1000:], raw_data[-1000:], color='blue', alpha=0.8)
    ax1.set_title(f"{title} - Raw Data (Last 1000 Samples)")
    ax1.set_ylabel('Amplitude')
    ax1.grid(True, alpha=0.3)
    
    # 绘制频带功率柱状图
    bands = list(band_powers.keys())
    powers = list(band_powers.values())
    colors = ['r', 'g', 'b', 'y', 'm']
    ax2.bar(bands, powers, color=colors)
    ax2.set_title("EEG Band Powers (Relative)")
    ax2.set_xlabel('EEG Bands')
    ax2.set_ylabel('Power (%)')  # 更新为百分比
    ax2.grid(True, alpha=0.3)
    ax2.set_ylim(0, 100)  # 设置y轴上限为100%
    
    # 显示数值
    for i, v in enumerate(powers):
        ax2.text(i, v, f'{v:.2f}%', ha='center', va='bottom')  # 显示为百分比
    
    plt.tight_layout()
    plt.show()

def visualize_band_powers(band_powers, title="EEG Band Powers"):
    """使用柱状图可视化各频带功率
    
    参数:
        band_powers: dict，包含各频带功率
        title: str，图表标题
    """
    plt.figure(figsize=(10, 6))
    
    # 获取频带名称和对应功率
    bands = list(band_powers.keys())
    powers = list(band_powers.values())
    
    # 设置颜色
    colors = ['r', 'g', 'b', 'y', 'm']
    
    # 绘制柱状图
    plt.bar(bands, powers, color=colors)
    
    # 添加标题和标签
    plt.title(title)
    plt.xlabel('EEG Bands')
    plt.ylabel('Power (%)')  # 更新为百分比
    plt.ylim(0, 100)  # 设置y轴上限为100%
    
    # 添加网格
    plt.grid(True, alpha=0.3)
    
    # 显示数值
    for i, v in enumerate(powers):
        plt.text(i, v, f'{v:.2f}%', ha='center', va='bottom')  # 显示为百分比
    
    plt.tight_layout()
    plt.show()

def save_edf(data, sample_rate, start_time, file_path):
    """将原始EEG数据保存为EDF格式"""
    try:
        # 创建MNE原始数据对象
        ch_names = ['EEG']
        ch_types = ['eeg']
        sfreq = sample_rate  # 使用实际的采样率
        info = mne.create_info(ch_names=ch_names, sfreq=sfreq, ch_types=ch_types)
        
        # 将数据转换为numpy数组并调整形状
        data_array = np.array(data, dtype=np.float64)
        # TGAM传感器输出的原始EEG数据单位为微伏（μV）
        # EDF格式通常使用毫伏（mV）单位，因此需要进行转换
        data_array = data_array / 1000  # 从μV转换为mV
        data_array = data_array.reshape(1, -1)  # 1通道，n个样本
        
        # 创建原始数据对象
        raw = mne.io.RawArray(data_array, info)
        
        # 设置开始时间
        if start_time:
            raw.set_meas_date(start_time)
        
        # 保存为EDF文件
        raw.export(file_path, fmt='edf', overwrite=True)
        print(f"Data saved successfully to {file_path}")
        print(f"Saved with sample rate: {sample_rate:.2f} Hz")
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

    # 设置绘图 - 使用两个子图
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 10), sharex=False, gridspec_kw={'height_ratios': [3, 2]})
    
    # 添加SNR测试按钮
    ax_button = plt.axes([0.81, 0.01, 0.1, 0.05])
    btn_snr = Button(ax_button, 'SNR Test')
    
    # 初始化原始数据图
    line, = ax1.plot([], [], '-b', lw=1, alpha=0.8)
    ax1.set_title('TGAM Raw EEG Data (Real-time)')
    ax1.set_xlabel('Time (s)')
    ax1.set_ylabel('Amplitude (μV)')
    ax1.grid(True, alpha=0.3)
    
    # 添加统计指标文本标签
    stats_text = ax1.text(0.02, 0.95, '', transform=ax1.transAxes, 
                         verticalalignment='top', bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))
    
    # 初始化频带功率图
    initial_bands = list(eeg_bands.keys())
    initial_powers = [0] * len(initial_bands)
    colors = ['r', 'g', 'b', 'y', 'm']
    bars = ax2.bar(initial_bands, initial_powers, color=colors)
    ax2.set_title('EEG Band Powers (Real-time)')
    ax2.set_xlabel('EEG Bands')
    ax2.set_ylabel('Relative Power (%)')  # 更新为百分比
    ax2.grid(True, alpha=0.3)
    ax2.set_ylim(0, 100)  # 设置y轴上限为100%
    
    # 初始化数值标签
    text_labels = []
    for i, (bar, power) in enumerate(zip(bars, initial_powers)):
        text = ax2.text(bar.get_x() + bar.get_width()/2, power + 0.01, f'{power:.4f}',
                       ha='center', va='bottom', fontsize=10)
        text_labels.append(text)
    
    # 定义SNR测试按钮的回调函数
    def on_snr_test(event):
        start_snr_test(reader, ax1, stats_text)
    
    # 连接按钮的回调函数
    btn_snr.on_clicked(on_snr_test)

    # 创建动画
    ani = animation.FuncAnimation(fig, animate, fargs=(reader, ax1, ax2, line, bars, text_labels, stats_text), 
                                  interval=50, blit=True)

    try:
        plt.show()
    except KeyboardInterrupt:
        pass
    finally:
        # 停止数据采集
        # 记录结束时间
        reader.parser.end_time = time.time()
        # 计算实际采样率
        reader.calculate_actual_sample_rate()
        
        # 计算串口数据包频率
        start_time = reader.get_start_time()
        end_time = reader.get_end_time()
        packet_count = reader.get_packet_count()
        if start_time and end_time:
            duration = end_time - start_time
            if duration > 0:
                packet_frequency = packet_count / duration
                print(f"Serial port packet frequency: {packet_frequency:.2f} Hz")
        
        # 获取EEG数据频率
        eeg_frequency = reader.get_sample_rate()
        print(f"Final EEG data frequency: {eeg_frequency:.2f} Hz")
        
        # 打印性能统计信息
        reader.print_performance_stats()
        
        reader.stop()
        
        # 保存EDF文件
        print("Saving data to EDF file...")
        all_data = reader.get_all_raw_data()
        sample_rate = reader.get_sample_rate()
        start_time = reader.get_start_time()
        
        if all_data:
            save_edf(all_data, sample_rate, start_time, save_path)
            print(f"Saved {len(all_data)} samples with sample rate {sample_rate:.2f} Hz")
            
            # 提取并可视化频带功率
            print("\nExtracting EEG band powers...")
            # 使用5秒窗口计算相对功率
            window_sec = 5
            band_powers = extract_all_bands(np.array(all_data), sample_rate, window_sec, relative=True)
            
            # 打印频带功率
            print("\nEEG Band Powers (relative):")
            for band_name, power in band_powers.items():
                print(f"{band_name}: {power:.2f}%")
            
            # 可视化原始数据和频带功率
            print("\nVisualizing combined EEG data...")
            visualize_combined(np.array(all_data), sample_rate, band_powers, title="Combined EEG Data")
        else:
            print("No data to save.")

if __name__ == "__main__":
    main()