import sys
import os
import threading
import time
import numpy as np
import json
from scipy import signal
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QObject, pyqtSlot, QTimer, pyqtSignal

# 导入自定义模块
from guixj import EEGGUI
from serial_comm import SerialCommunication
from eeg_parser import EEGDataParser
from data_preprocessor import EEGDataPreprocessor
from real_time_stimulation_control import RealTimeStimulationController

# ==========================================
# DSP 辅助计算函数
# ==========================================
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
        
        if len(peaks) < 1: return 0
            
        peak_values_all = envelope[peaks]
        
        if max_limit is not None:
            valid_mask = peak_values_all < max_limit
            peak_values = peak_values_all[valid_mask]
            if len(peak_values) == 0: return 0
        else:
            peak_values = peak_values_all
        
        if len(peak_values) >= 3:
            top_3_indices = np.argsort(peak_values)[-3:]
            top_3_values = peak_values[top_3_indices]
            signal_power = np.min(top_3_values)
        else:
            signal_power = np.mean(peak_values)

        noise_mask = envelope < threshold
        if np.sum(noise_mask) == 0: return 0
            
        noise_envelope = envelope[noise_mask]
        noise_floor = np.mean(noise_envelope)
        
        if noise_floor == 0: return 0
        
        return signal_power / noise_floor
    except Exception as e:
        print(f"Error in dynamic SNR: {e}")
        return 0

# ==========================================
# 主系统类
# ==========================================

class EEGSystem(QObject):
    snr_updated = pyqtSignal(float, bool, str) 
    loss_rate_updated = pyqtSignal(float, float) # [新增] 丢包率信号 (loss_rate, real_sample_rate)
    background_color_updated = pyqtSignal(str) 
    calibration_finished = pyqtSignal(float, float) 

    def __init__(self):
        super().__init__()
        
        # 初始化各模块
        self.gui = EEGGUI()
        self.serial_comm = SerialCommunication()
        self.eeg_parser = EEGDataParser(num_channels=1, sample_rate=250)
        self.preprocessor = EEGDataPreprocessor(sample_rate=250)
        self.stim_controller = None
        
        # 连接信号
        self.connect_signals()
        
        # 状态变量
        self.is_acquiring = False
        self.collected_data = []
        self.start_time = None
        self.end_time = None
        self.save_dir = None
        self.acquisition_config = None
        
        # 电刺激状态变量
        self.is_stim_connected = False
        self.stim_intensity = 20
        self.stim_frequency = 20
        
        # 开环控制相关变量
        self.open_loop_control_enabled = False
        self.eeg_threshold = 500
        self.stimulation_timer = None
        self.stimulation_active = False
        
        # 实时频带提取相关
        self.real_time_buffer = []
        self.real_time_buffer_size = 2500
        self.band_extraction_counter = 0
        self.band_extraction_interval = 500
        
        # SNR 与 校准相关变量
        self.snr_value = 0
        self.snr_good = False
        self.is_calibrating = False
        self.calibration_buffer = [] 
        
        # 动态SNR监测变量
        self.blink_threshold = None
        self.blink_max_limit = None
        self.last_dynamic_snr_time = time.time()
        self.raw_data_history = [] 
        self.history_max_len = 250 * 20 

        # [新增] 丢包率计算相关变量
        self.packet_count = 0
        self.last_stats_time = time.time()
        self.last_packet_count = 0
        self.current_packet_loss_rate = 0.0
        self.real_sample_rate = 0.0

        # [新增] 噪声监测相关变量
        self.current_noise_level = 0.0
        self.noise_high_start_time = None
        self.noise_too_high_confirmed = False
        self.last_noise_check_time = time.time()
        
        # [新增] 实时滤波状态
        self.filter_low = 0.1
        self.filter_high = 30.0
        self.notch_enabled = True
        self.sos_band = None
        self.zi_band = None
        self.sos_notch = None
        self.zi_notch = None
        self.update_filters() # 初始化滤波器

    def connect_signals(self):
        """连接GUI信号"""
        # EEG相关信号
        self.gui.connect_serial.connect(self.connect_serial)
        self.gui.disconnect_serial.connect(self.disconnect_serial)
        self.gui.start_acquisition.connect(self.start_acquisition)
        self.gui.stop_acquisition.connect(self.stop_acquisition)
        self.gui.save_data.connect(self.save_data)
        
        # 电刺激相关信号 (修改为单通道)
        self.gui.connect_stimulator.connect(self.on_stim_connect_clicked)
        self.gui.disconnect_stimulator.connect(self.on_stim_disconnect_clicked)
        self.gui.stim_on.connect(self.on_stim_on_clicked)
        self.gui.stim_off.connect(self.on_stim_off_clicked)
        self.gui.stim_update_params.connect(self.on_stim_params_changed)
        self.gui.stop_all_stimulation.connect(self.on_stim_stop_clicked)
        
        # 开环控制相关信号
        self.gui.open_loop_control_toggled.connect(self.on_open_loop_toggled)
        self.gui.threshold_value_changed.connect(self.on_threshold_value_changed)
        
        # 滤波参数信号
        self.gui.filter_params_changed.connect(self.on_filter_params_changed)
        
        # SNR测试按钮信号
        if hasattr(self.gui, 'start_snr_test'):
            self.gui.start_snr_test.connect(self.start_snr_calibration)
        
        # 内部信号连接到GUI更新函数
        self.snr_updated.connect(self.gui_update_snr)
        self.loss_rate_updated.connect(self.gui_update_loss_rate) # [新增]
        self.background_color_updated.connect(self.gui_update_background)
        self.calibration_finished.connect(self.gui_calibration_finished)

    def gui_update_snr(self, value, is_good, status_text):
        if hasattr(self.gui, 'update_snr_display'):
            self.gui.update_snr_display(value, is_good, status_text)
            
            # [新增] 更新大号信号质量标签
            # 逻辑：如果 SNR < 2.0 或者 噪声过大，则为 BAD
            quality_state = "BAD"
            quality_color = "red"
            
            # 如果正在校准，显示 CALIB
            if status_text == "Calibrating...":
                quality_state = "CALIB"
                quality_color = "orange"
            elif is_good and not self.noise_too_high_confirmed:
                quality_state = "GOOD"
                quality_color = "green"
            
            self.gui.update_quality_indicator_signal.emit(quality_state, quality_color)
            
        else:
            self.gui.log_status(f"SNR Update: {value:.2f} - {status_text}")

    def gui_update_loss_rate(self, loss, rate):
        if hasattr(self.gui, 'update_loss_display'):
            self.gui.update_loss_display(loss, rate)

    def gui_update_background(self, color_hex):
        if hasattr(self.gui, 'set_background_color'):
            self.gui.set_background_color(color_hex)

    def gui_calibration_finished(self, snr, threshold):
        self.gui.log_status(f"校准完成! SNR: {snr:.2f}, 阈值: {threshold:.2f}")

    # [新增] 更新滤波器系数
    def update_filters(self):
        fs = 250.0
        # 带通滤波器 (Butterworth)
        try:
            # 使用 Second-Order Sections (SOS) 以提高稳定性
            self.sos_band = signal.butter(4, [self.filter_low, self.filter_high], btype='bandpass', fs=fs, output='sos')
            self.zi_band = signal.sosfilt_zi(self.sos_band)
        except Exception as e:
            print(f"Filter update error: {e}")
        
        # 陷波滤波器 (Notch 20Hz)
        if self.notch_enabled:
            try:
                # Q factor = 5 (降低Q值以提高稳定性和效果)
                b, a = signal.iirnotch(20.0, 5.0, fs=fs)
                self.sos_notch = signal.tf2sos(b, a)
                self.zi_notch = signal.sosfilt_zi(self.sos_notch)
            except Exception as e:
                print(f"Notch update error: {e}")
        else:
            self.sos_notch = None

    @pyqtSlot(float, float, bool)
    def on_filter_params_changed(self, low, high, notch):
        self.filter_low = low
        self.filter_high = high
        self.notch_enabled = notch
        self.update_filters()
        self.gui.log_status(f"滤波器更新: Bandpass {low}-{high}Hz, Notch {'ON' if notch else 'OFF'}")

    @pyqtSlot(str, int)
    def connect_serial(self, port, baudrate):
        """连接串口"""
        success = self.serial_comm.connect(port, baudrate)
        if success:
            self.gui.update_connection_status(True)
            self.serial_comm.start_reading(self.on_data_received)
            # 重置统计数据
            self.packet_count = 0
            self.last_stats_time = time.time()
            self.last_packet_count = 0
            # 重置滤波器状态
            self.update_filters()
        else:
            self.gui.show_error(f"无法连接到串口 {port}")
    
    @pyqtSlot()
    def disconnect_serial(self):
        """断开串口"""
        self.serial_comm.disconnect()
        self.gui.update_connection_status(False)
    
    def on_data_received(self, raw_data):
        """处理接收到的数据"""
        try:
            parsed_frames = self.eeg_parser.parse_data(raw_data)
            
            # [新增] 增加包计数
            self.packet_count += len(parsed_frames)
            
            # [新增] 1. 周期性计算丢包率 (每1秒)
            current_time = time.time()
            if current_time - self.last_stats_time >= 1.0:
                packets_received = self.packet_count - self.last_packet_count
                time_diff = current_time - self.last_stats_time
                
                # 计算实际采样率
                self.real_sample_rate = packets_received / time_diff
                
                # 计算丢包率 (假设理论采样率250Hz)
                expected_packets = 250 * time_diff
                if expected_packets > 0:
                    loss_ratio = (expected_packets - packets_received) / expected_packets
                    self.current_packet_loss_rate = max(0.0, min(250.0, loss_ratio * 100))
                
                self.loss_rate_updated.emit(self.current_packet_loss_rate, self.real_sample_rate)
                
                self.last_stats_time = current_time
                self.last_packet_count = self.packet_count

            for frame in parsed_frames:
                raw_val = frame['raw_wave']
                
                # [新增] 实时滤波处理
                processed_val = raw_val
                if raw_val is not None:
                    # 1. 带通滤波
                    if self.sos_band is not None and self.zi_band is not None:
                        processed_val, self.zi_band = signal.sosfilt(self.sos_band, [processed_val], zi=self.zi_band)
                        processed_val = processed_val[0]
                    
                    # 2. 陷波滤波
                    if self.notch_enabled and self.sos_notch is not None and self.zi_notch is not None:
                        processed_val, self.zi_notch = signal.sosfilt(self.sos_notch, [processed_val], zi=self.zi_notch)
                        processed_val = processed_val[0]

                # SNR 数据缓冲与逻辑 (使用滤波后的数据进行SNR计算可能更准确，但这里为了检测原始噪声，使用raw_val)
                # 实际上，为了检测电极接触不良，原始数据的噪声更重要
                if raw_val is not None:
                    if self.is_calibrating:
                        self.calibration_buffer.append(raw_val)
                    
                    self.raw_data_history.append(raw_val)
                    if len(self.raw_data_history) > self.history_max_len:
                        self.raw_data_history.pop(0)

                    # [新增] 2. 噪声监测逻辑 (每0.2秒检查一次)
                    if current_time - self.last_noise_check_time >= 0.2:
                        if len(self.raw_data_history) > 500:
                            recent_data = np.array(self.raw_data_history[-500:]) # 最近2秒
                            env = calculate_envelope(recent_data, 250)
                            self.current_noise_level = np.mean(env)
                            
                            if self.current_noise_level > 100:
                                if self.noise_high_start_time is None:
                                    self.noise_high_start_time = current_time
                                elif current_time - self.noise_high_start_time >= 5.0:
                                    self.noise_too_high_confirmed = True
                            else:
                                self.noise_high_start_time = None
                                self.noise_too_high_confirmed = False
                        self.last_noise_check_time = current_time

                    # [修改] 3. 背景颜色更新逻辑 (优先级：校准 > 噪声 > SNR)
                    if self.is_calibrating:
                        pass # 校准线程会处理颜色
                    elif self.noise_too_high_confirmed:
                        self.background_color_updated.emit('#FFCCCC') # 红色警告
                        self.snr_updated.emit(self.snr_value, False, "NOISE HIGH!")
                    elif self.snr_good:
                        self.background_color_updated.emit('#e6ffe6') # 绿色
                    else:
                        self.background_color_updated.emit('#ffe6e6') # 默认/差

                    # 4. 动态 SNR 计算 (仅在噪声正常时进行)
                    if self.blink_threshold is not None and \
                       (current_time - self.last_dynamic_snr_time) >= 20.0 and \
                       not self.is_calibrating and \
                       not self.noise_too_high_confirmed: # 增加噪声判断
                        
                        if len(self.raw_data_history) >= 3000:
                            window_data = np.array(self.raw_data_history)
                            new_snr = calculate_dynamic_snr(window_data, self.blink_threshold, 250.0, self.blink_max_limit) / 2
                            
                            if new_snr > 0:
                                self.snr_value = new_snr
                                self.snr_good = new_snr > 1.5
                                self.snr_updated.emit(self.snr_value, self.snr_good, "Dynamic")
                            
                        self.last_dynamic_snr_time = current_time

                # 实时显示数据
                signal_quality = frame['signal_quality']
                
                self.log_counter = getattr(self, 'log_counter', 0) + 1
                if self.log_counter % 5 == 0:
                    self.log_counter = 0
                
                if raw_val is not None:
                    # [修改] 发送滤波后的数据给GUI显示
                    self.gui.add_raw_data(processed_val)
                    
                    # [修改] 开环控制使用滤波后的数据
                    if self.open_loop_control_enabled:
                        if abs(processed_val) > self.eeg_threshold:
                            self.trigger_stimulation()
                    
                    self.band_extraction_counter += 1
                    
                    # 频带提取使用滤波后的数据
                    self.real_time_buffer.append(processed_val)
                    if len(self.real_time_buffer) > self.real_time_buffer_size:
                        self.real_time_buffer.pop(0)
                    
                    if self.band_extraction_counter >= self.band_extraction_interval and len(self.real_time_buffer) >= self.real_time_buffer_size:
                        self.band_extraction_counter = 0
                        buffer_array = np.array(self.real_time_buffer).reshape(-1, 1)
                        bandwaveforms = self.preprocessor.extract_bandwaveforms(buffer_array)
                        
                        for band, waveform in bandwaveforms.items():
                            latest_value = waveform[-1, 0]
                            self.gui.add_band_data(band, latest_value)
                
                if frame['signal_quality'] is not None:
                    self.gui.add_signal_quality(frame['signal_quality'])
                
                if self.is_acquiring:
                    # [注意] 保存原始数据，不保存滤波后的数据
                    self.collected_data.append(frame)
        except Exception as e:
            pass
    
    def start_snr_calibration(self):
        """启动SNR校准线程"""
        if self.is_calibrating:
            self.gui.log_status("校准已在进行中...")
            return
        
        # [新增] 检查噪声水平
        if self.noise_too_high_confirmed:
            self.gui.show_error("无法开始校准：环境噪声过大 (>100uV)。请检查佩戴或环境干扰。")
            return
            
        cal_thread = threading.Thread(target=self._run_calibration_logic)
        cal_thread.daemon = True
        cal_thread.start()

    def _run_calibration_logic(self):
        """在独立线程中运行校准逻辑"""
        self.is_calibrating = True
        self.calibration_buffer = [] 
        self.background_color_updated.emit('#FFFFCC') 
        self.gui.log_status("--- 开始 SNR 校准 ---")
        self.snr_updated.emit(0, False, "Calibrating...")

        self.gui.log_status("请保持睁眼静止 5 秒...")
        time.sleep(5)
        
        current_len = len(self.calibration_buffer)
        rest_idx_end = current_len
        rest_idx_start = max(0, current_len - int(5 * 250))
        
        self.gui.log_status("请在接下来的 10 秒内眨眼 3 次...")
        time.sleep(10)
        
        current_len_final = len(self.calibration_buffer)
        blink_idx_start = rest_idx_end
        blink_idx_end = current_len_final
        
        full_data = list(self.calibration_buffer)
        rest_data = full_data[rest_idx_start:rest_idx_end]
        blink_data = full_data[blink_idx_start:blink_idx_end]
        
        if len(rest_data) < 100 or len(blink_data) < 100:
            self.gui.log_status("数据不足，校准失败")
            self.is_calibrating = False
            self.background_color_updated.emit('#ffffff') 
            return

        snr, min_peak_val = calculate_blink_snr(np.array(rest_data), np.array(blink_data), 250.0)
        
        self.snr_value = snr
        self.snr_good = snr > 1.5
        
        if min_peak_val > 0:
            self.blink_threshold = min_peak_val * (2/3)
            self.blink_max_limit = min_peak_val * 1.5
            self.last_dynamic_snr_time = time.time()
            self.gui.log_status(f"动态阈值已设定: {self.blink_threshold:.2f}")
        else:
            self.gui.log_status("未检测到有效眨眼，无法设定动态阈值")

        self.is_calibrating = False
        self.calibration_finished.emit(snr, self.blink_threshold if self.blink_threshold else 0)
        self.snr_updated.emit(snr, self.snr_good, "Static")
        
        if self.snr_good:
            self.background_color_updated.emit('#e6ffe6') 
        else:
            self.background_color_updated.emit('#ffe6e6') 

    @pyqtSlot(dict)
    def start_acquisition(self, config):
        self.acquisition_config = config
        self.save_dir = config['save_dir']
        self.collected_data = []
        self.is_acquiring = True
        self.gui.update_acquisition_status(True)
        self.gui.log_status("开始数据采集")
        self.gui.log_status(f"开始采集，配置: {config}")
    
    @pyqtSlot()
    def stop_acquisition(self):
        self.is_acquiring = False
        self.gui.update_acquisition_status(False)
        self.gui.update_progress(100)
        self.gui.log_status(f"采集结束，共采集 {len(self.collected_data)} 帧数据")
        # [修改] 停止记录后，不触发自动保存
        # if self.collected_data:
        #    self.save_data(self.save_dir)
        self.gui.log_status("注意：数据未保存。请点击'保存数据'按钮进行保存。")
    
    @pyqtSlot(str)
    def save_data(self, save_dir):
        if not self.collected_data:
            self.gui.show_error("没有可保存的数据")
            return
        
        try:
            if not os.path.exists(save_dir):
                os.makedirs(save_dir)
            
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            
            raw_file = os.path.join(save_dir, f"eeg_raw_{timestamp}.json")
            with open(raw_file, 'w') as f:
                json.dump(self.collected_data, f, indent=4)
            
            raw_wave_data = np.array([frame['raw_wave'] for frame in self.collected_data if frame['raw_wave'] is not None])
            timestamps = np.array([frame['timestamp'] for frame in self.collected_data if frame['raw_wave'] is not None])
            
            if len(raw_wave_data) > 0:
                channels_data = raw_wave_data.reshape(-1, 1)
                mne_processed_data = self.preprocessor.preprocess_with_mne(channels_data)
                bandpowers = self.preprocessor.extract_frequency_bands(mne_processed_data)
                bandwaveforms = self.preprocessor.extract_bandwaveforms(mne_processed_data)
                
                mne_processed_file = os.path.join(save_dir, f"eeg_mne_processed_{timestamp}.npy")
                np.save(mne_processed_file, mne_processed_data)
                
                bandpower_file = os.path.join(save_dir, f"eeg_bandpowers_{timestamp}.json")
                bandpower_dict = {band: power.tolist() for band, power in bandpowers.items()}
                with open(bandpower_file, 'w') as f:
                    json.dump(bandpower_dict, f, indent=4)
                
                for band, waveform in bandwaveforms.items():
                    band_file = os.path.join(save_dir, f"eeg_{band}_{timestamp}.npy")
                    np.save(band_file, waveform)
                
                edf_file = os.path.join(save_dir, f"eeg_{timestamp}.edf")
                self.preprocessor.save_as_eeg_format(mne_processed_data, edf_file)
                
                timestamp_file = os.path.join(save_dir, f"timestamps_{timestamp}.npy")
                np.save(timestamp_file, timestamps)
                
                config_file = os.path.join(save_dir, f"config_{timestamp}.json")
                with open(config_file, 'w') as f:
                    json.dump({
                        'acquisition_config': self.acquisition_config,
                        'num_channels': self.eeg_parser.num_channels,
                        'sample_rate': self.eeg_parser.sample_rate,
                        'num_samples': len(self.collected_data),
                        'bandpowers': bandpower_dict
                    }, f, indent=4)
                
                bandpower_info = "\n".join([f"{band}: {power[0]:.2f} μV²" for band, power in bandpowers.items()])
                self.gui.log_status(f"频带功率:\n{bandpower_info}")
                
                self.gui.show_info(f"数据保存成功！\n原始数据: {raw_file}\nMNE预处理数据: {mne_processed_file}\n标准EDF格式: {edf_file}")
                self.gui.log_status(f"数据已保存到 {save_dir}")
            else:
                self.gui.show_error("没有有效的原始波形数据用于预处理")
                
        except Exception as e:
            self.gui.show_error(f"保存数据失败: {str(e)}")
            self.gui.log_status(f"保存数据失败: {str(e)}")
    
    def on_stim_connect_clicked(self):
        try:
            stim_port = self.gui.stim_port_combo.currentText()
            self.stim_controller = RealTimeStimulationController(
                port=stim_port, 
                baudrate=115200
            )
            success = self.stim_controller.connect()
            if success:
                self.stim_controller.start_listening()
                self.is_stim_connected = True
                self.gui.update_stimulation_status(True)
                self.gui.log_status(f"成功连接到刺激器，端口: {stim_port}")
            else:
                self.gui.show_error(f"无法连接到刺激器，端口: {stim_port}")
        except Exception as e:
            self.gui.show_error(f"连接刺激器失败: {str(e)}")
    
    def on_stim_disconnect_clicked(self):
        try:
            if self.stim_controller:
                self.stim_controller.disconnect()
                self.is_stim_connected = False
                self.gui.update_stimulation_status(False)
                self.gui.log_status("已断开与刺激器的连接")
        except Exception as e:
            self.gui.show_error(f"断开刺激器失败: {str(e)}")
    
    # [修改] 单通道刺激控制逻辑
    def on_stim_params_changed(self, intensity, frequency):
        self.stim_intensity = intensity
        self.stim_frequency = frequency
        # 注意：这里假设 RealTimeStimulationController 有 set_frequency 方法
        # 如果没有，需要修改控制器代码
        if self.is_stim_connected and self.stim_controller:
             self.stim_controller.set_intensity1(intensity)
             # self.stim_controller.set_frequency(frequency) # 假设的方法
             pass

    def on_stim_on_clicked(self):
        try:
            if not self.is_stim_connected:
                self.gui.show_error("请先连接刺激器")
                return
            
            # 设置参数
            self.stim_controller.set_intensity1(self.stim_intensity)
            # 如果控制器支持频率设置，在这里调用
            # self.stim_controller.set_frequency(self.stim_frequency) 
            
            self.stim_controller.ch1_on()
            self.gui.log_status(f"已开启刺激，强度: {self.stim_intensity}, 频率: {self.stim_frequency}")
        except Exception as e:
            self.gui.show_error(f"开启刺激失败: {str(e)}")
    
    def on_stim_off_clicked(self):
        try:
            if not self.is_stim_connected:
                self.gui.show_error("请先连接刺激器")
                return
            self.stim_controller.ch1_off()
            self.stimulation_active = False
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
            self.gui.log_status("已关闭刺激")
        except Exception as e:
            self.gui.show_error(f"关闭刺激失败: {str(e)}")
            self.stimulation_active = False
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
    
    def on_open_loop_toggled(self, checked):
        self.open_loop_control_enabled = checked
        status = "开启" if checked else "关闭"
        self.gui.log_status(f"开环控制已{status}")
    
    def on_threshold_value_changed(self, value):
        self.eeg_threshold = value
        self.gui.log_status(f"EEG信号阈值已设置为: {value}")
    
    def trigger_stimulation(self):
        try:
            if not self.is_stim_connected:
                self.gui.log_status("开环控制: 刺激器未连接，无法触发刺激")
                return
            
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
            
            # 触发时使用当前设置的强度和频率
            self.stim_controller.set_intensity1(self.stim_intensity)
            self.stim_controller.ch1_on()
            
            self.stimulation_active = True
            self.gui.log_status("开环控制: 检测到EEG信号超过阈值，触发10秒电刺激")
            
            import threading
            self.stimulation_timer = threading.Timer(10.0, self.stop_stimulation)
            self.stimulation_timer.start()
            self.gui.log_status(f"开环控制: 10秒定时器已启动")
        except Exception as e:
            self.gui.log_status(f"开环控制: 触发刺激失败: {str(e)}")
            self.stimulation_active = False
    
    def stop_stimulation(self):
        try:
            if self.is_stim_connected and self.stim_controller:
                self.stim_controller.ch1_off()
                self.stim_controller.all_off()
            
            self.stimulation_active = False
            
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
            
            self.gui.log_status("开环控制: 10秒电刺激已停止")
        except Exception as e:
            self.gui.log_status(f"开环控制: 停止刺激失败: {str(e)}")
            self.stimulation_active = False
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
    
    def on_stim_stop_clicked(self):
        try:
            if self.is_stim_connected and self.stim_controller:
                self.stim_controller.all_off()
            self.stimulation_active = False
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
            self.gui.log_status("已停止所有刺激，开环控制状态已重置")
        except Exception as e:
            self.gui.show_error(f"停止刺激失败: {str(e)}")
            self.stimulation_active = False
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
    
    def run(self):
        self.gui.show()
        return app.exec_()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    eeg_system = EEGSystem()
    sys.exit(eeg_system.run())