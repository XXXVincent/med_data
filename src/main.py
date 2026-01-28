import sys
import os
import threading
import time
import numpy as np
import json
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QObject, pyqtSlot, QTimer

# 导入自定义模块
from gui import EEGGUI
from serial_comm import SerialCommunication
from eeg_parser import EEGDataParser
from data_preprocessor import EEGDataPreprocessor
from real_time_stimulation_control import RealTimeStimulationController

class EEGSystem(QObject):
    def __init__(self):
        super().__init__()
        
        # 初始化各模块
        self.gui = EEGGUI()
        self.serial_comm = SerialCommunication()
        self.eeg_parser = EEGDataParser(num_channels=1, sample_rate=512)  # TGAM设备为1通道，512Hz采样率
        self.preprocessor = EEGDataPreprocessor()
        self.stim_controller = None  # 电刺激控制器，将在连接时初始化
        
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
        
        # 开环控制相关变量
        self.open_loop_control_enabled = False
        self.eeg_threshold = 500
        self.stimulation_timer = None
        self.stimulation_active = False
        
        # 数据采集线程
        self.acquisition_thread = None
        
        # 实时频带提取相关
        self.real_time_buffer = []
        self.real_time_buffer_size = 512  # 1秒数据用于实时频带提取（512Hz采样率）
        self.band_extraction_counter = 0
        self.band_extraction_interval = 100  # 每100个数据点提取一次频带
        
        # EDF播放相关变量
        self.edf_data = None
        self.edf_sample_rate = None
        self.edf_num_channels = None
        self.edf_num_samples = None
        self.edf_current_sample = 0
        self.edf_playing = False
        self.edf_paused = False
        self.edf_playback_timer = None
        self.edf_playback_speed = 1.0
    
    def connect_signals(self):
        """连接GUI信号"""
        # EEG相关信号
        self.gui.connect_serial.connect(self.connect_serial)
        self.gui.disconnect_serial.connect(self.disconnect_serial)
        self.gui.start_acquisition.connect(self.start_acquisition)
        self.gui.stop_acquisition.connect(self.stop_acquisition)
        self.gui.save_data.connect(self.save_data)
        
        # 电刺激相关信号
        self.gui.connect_stimulator.connect(self.on_stim_connect_clicked)
        self.gui.disconnect_stimulator.connect(self.on_stim_disconnect_clicked)
        self.gui.ch1_on.connect(self.on_ch1_on_clicked)
        self.gui.ch1_off.connect(self.on_ch1_off_clicked)
        self.gui.ch2_on.connect(self.on_ch2_on_clicked)
        self.gui.ch2_off.connect(self.on_ch2_off_clicked)
        self.gui.stop_all_stimulation.connect(self.on_stim_stop_clicked)
        
        # 开环控制相关信号
        self.gui.open_loop_control_toggled.connect(self.on_open_loop_toggled)
        self.gui.threshold_value_changed.connect(self.on_threshold_value_changed)
        
        # EDF播放相关信号
        self.gui.load_edf_file.connect(self.load_edf_file)
        self.gui.play_edf.connect(self.play_edf_data)
        self.gui.pause_edf.connect(self.pause_edf_data)
        self.gui.stop_edf.connect(self.stop_edf_data)
    
    @pyqtSlot(str, int)
    def connect_serial(self, port, baudrate):
        """连接串口"""
        success = self.serial_comm.connect(port, baudrate)
        if success:
            self.gui.update_connection_status(True)
            # 设置数据回调
            self.serial_comm.start_reading(self.on_data_received)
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
            # 解析数据
            parsed_frames = self.eeg_parser.parse_data(raw_data)
            
            # 处理解析后的数据
            for frame in parsed_frames:
                # 实时显示数据 - 适应TGAM解析器的数据格式
                signal_quality = frame['signal_quality']
                # 将信号质量数值转换为描述
                if signal_quality is None:
                    quality_desc = "未检测"
                elif signal_quality == 200:
                    quality_desc = "无信号"
                elif signal_quality > 150:
                    quality_desc = "很差"
                elif signal_quality > 100:
                    quality_desc = "较差"
                elif signal_quality > 50:
                    quality_desc = "一般"
                elif signal_quality > 0:
                    quality_desc = "良好"
                else:
                    quality_desc = "优秀"
                
                # 优化：减少日志更新频率，每5个数据点记录一次
                self.log_counter = getattr(self, 'log_counter', 0) + 1
                if self.log_counter % 5 == 0:
                    display_str = f"原始波形: {frame['raw_wave']} | 信号质量: {signal_quality} ({quality_desc}) | "
                    display_str += f"心率: {frame['heart_rate']} | 时间戳: {frame['timestamp']}"
                    self.gui.log_data(display_str)
                    self.log_counter = 0
                
                # 更新GUI绘图
                if frame['raw_wave'] is not None:
                    # 添加原始数据到GUI
                    self.gui.add_raw_data(frame['raw_wave'])
                    
                    # 开环控制逻辑：检测EEG信号是否超过阈值
                    # 优化：在开环控制启用时进行检查，无论是否有刺激活动
                    # 如果已经在刺激中，会延长刺激时间
                    if self.open_loop_control_enabled and frame['raw_wave'] is not None:
                        # 仅当信号超过阈值时才触发，减少不必要的计算
                        if abs(frame['raw_wave']) > self.eeg_threshold:
                            self.trigger_stimulation()
                    
                    # 实时频带提取
                    self.band_extraction_counter += 1
                    
                    # 将数据添加到实时缓冲区
                    self.real_time_buffer.append(frame['raw_wave'])
                    if len(self.real_time_buffer) > self.real_time_buffer_size:
                        self.real_time_buffer.pop(0)
                    
                    # 定期提取频带（每50个数据点）
                    if self.band_extraction_counter >= self.band_extraction_interval and len(self.real_time_buffer) >= self.real_time_buffer_size:
                        self.band_extraction_counter = 0
                        
                        # 转换为numpy数组并预处理
                        buffer_array = np.array(self.real_time_buffer).reshape(-1, 1)
                        
                        # 提取频带波形
                        bandwaveforms = self.preprocessor.extract_bandwaveforms(buffer_array)
                        
                        # 获取最新的频带数据并发送到GUI
                        for band, waveform in bandwaveforms.items():
                            # 获取波形的最后一个值或平均值
                            latest_value = waveform[-1, 0]
                            self.gui.add_band_data(band, latest_value)
                
                if frame['signal_quality'] is not None:
                    self.gui.add_signal_quality(frame['signal_quality'])
                
                # 保存数据
                if self.is_acquiring:
                    self.collected_data.append(frame)
        except Exception as e:
            self.gui.log_status(f"处理数据时发生异常: {str(e)}")
            # 继续执行，不中断数据采集
    
    @pyqtSlot(dict)
    def start_acquisition(self, config):
        """开始数据采集"""
        # 保存配置
        self.acquisition_config = config
        self.save_dir = config['save_dir']
        
        # 清空之前的数据
        self.collected_data = []
        
        # 更新状态
        self.is_acquiring = True
        self.gui.update_acquisition_status(True)
        self.gui.log_status("开始数据采集")
        
        # 不需要单独的采集线程，数据通过串口回调直接处理
        
        self.gui.log_status(f"开始采集，配置: {config}")
    
    # 移除不再使用的acquisition_loop方法
    # 数据采集现在直接通过串口回调处理，不需要单独的采集线程
    
    @pyqtSlot()
    def stop_acquisition(self):
        """停止数据采集"""
        self.is_acquiring = False
        self.gui.update_acquisition_status(False)
        self.gui.update_progress(100)
        
        self.gui.log_status(f"采集结束，共采集 {len(self.collected_data)} 帧数据")
        
        # 自动保存数据
        if self.collected_data:
            self.save_data(self.save_dir)
    
    @pyqtSlot(str)
    def save_data(self, save_dir):
        """保存采集的数据"""
        if not self.collected_data:
            self.gui.show_error("没有可保存的数据")
            return
        
        try:
            # 创建保存目录
            if not os.path.exists(save_dir):
                os.makedirs(save_dir)
            
            # 生成文件名（基于时间）
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            
            # 保存原始数据
            raw_file = os.path.join(save_dir, f"eeg_raw_{timestamp}.json")
            with open(raw_file, 'w') as f:
                json.dump(self.collected_data, f, indent=4)
            
            # 提取原始波形数据进行预处理（TGAM返回单通道原始数据）
            raw_wave_data = np.array([frame['raw_wave'] for frame in self.collected_data if frame['raw_wave'] is not None])
            timestamps = np.array([frame['timestamp'] for frame in self.collected_data if frame['raw_wave'] is not None])
            
            # 如果有有效的原始数据，进行预处理
            if len(raw_wave_data) > 0:
                # 为预处理准备数据格式：将一维数组转换为二维数组（n_samples, 1_channels）
                channels_data = raw_wave_data.reshape(-1, 1)
                
                # 1. 使用MNE进行预处理（去50Hz噪声）
                mne_processed_data = self.preprocessor.preprocess_with_mne(channels_data)
                
                # 2. 提取频带信息
                bandpowers = self.preprocessor.extract_frequency_bands(mne_processed_data)
                bandwaveforms = self.preprocessor.extract_bandwaveforms(mne_processed_data)
                
                # 3. 保存MNE预处理后的数据
                mne_processed_file = os.path.join(save_dir, f"eeg_mne_processed_{timestamp}.npy")
                np.save(mne_processed_file, mne_processed_data)
                
                # 4. 保存频带功率数据
                bandpower_file = os.path.join(save_dir, f"eeg_bandpowers_{timestamp}.json")
                # 将numpy数组转换为列表以便保存为JSON
                bandpower_dict = {band: power.tolist() for band, power in bandpowers.items()}
                with open(bandpower_file, 'w') as f:
                    json.dump(bandpower_dict, f, indent=4)
                
                # 5. 保存各频带波形
                for band, waveform in bandwaveforms.items():
                    band_file = os.path.join(save_dir, f"eeg_{band}_{timestamp}.npy")
                    np.save(band_file, waveform)
                
                # 6. 保存为标准EEG格式（EDF）
                edf_file = os.path.join(save_dir, f"eeg_{timestamp}.edf")
                self.preprocessor.save_as_eeg_format(mne_processed_data, edf_file)
                
                # 7. 保存时间戳
                timestamp_file = os.path.join(save_dir, f"timestamps_{timestamp}.npy")
                np.save(timestamp_file, timestamps)
                
                # 8. 保存配置信息
                config_file = os.path.join(save_dir, f"config_{timestamp}.json")
                with open(config_file, 'w') as f:
                    json.dump({
                        'acquisition_config': self.acquisition_config,
                        'num_channels': self.eeg_parser.num_channels,
                        'sample_rate': self.eeg_parser.sample_rate,
                        'num_samples': len(self.collected_data),
                        'bandpowers': bandpower_dict
                    }, f, indent=4)
                
                # 9. 在GUI中显示频带信息
                bandpower_info = "\n".join([f"{band}: {power[0]:.2f} μV²" for band, power in bandpowers.items()])
                self.gui.log_status(f"频带功率:\n{bandpower_info}")
                
                self.gui.show_info(f"数据保存成功！\n原始数据: {raw_file}\nMNE预处理数据: {mne_processed_file}\n标准EDF格式: {edf_file}")
                self.gui.log_status(f"数据已保存到 {save_dir}")
            else:
                self.gui.show_error("没有有效的原始波形数据用于预处理")
                
        except Exception as e:
            self.gui.show_error(f"保存数据失败: {str(e)}")
            self.gui.log_status(f"保存数据失败: {str(e)}")
    
    # 电刺激控制方法
    def on_stim_connect_clicked(self):
        """连接刺激器"""
        try:
            # 获取刺激器端口
            stim_port = self.gui.stim_port_combo.currentText()
            
            # 初始化刺激器控制器
            self.stim_controller = RealTimeStimulationController(
                port=stim_port, 
                baudrate=115200
            )
            
            # 连接刺激器
            success = self.stim_controller.connect()
            if success:
                # 开始监听串口数据
                self.stim_controller.start_listening()
                self.is_stim_connected = True
                self.gui.update_stimulation_status(True)
                self.gui.log_status(f"成功连接到刺激器，端口: {stim_port}")
            else:
                self.gui.show_error(f"无法连接到刺激器，端口: {stim_port}")
        except Exception as e:
            self.gui.show_error(f"连接刺激器失败: {str(e)}")
    
    def on_stim_disconnect_clicked(self):
        """断开刺激器"""
        try:
            if self.stim_controller:
                self.stim_controller.disconnect()
                self.is_stim_connected = False
                self.gui.update_stimulation_status(False)
                self.gui.log_status("已断开与刺激器的连接")
        except Exception as e:
            self.gui.show_error(f"断开刺激器失败: {str(e)}")
    
    def on_ch1_on_clicked(self):
        """通道1开启"""
        try:
            if not self.is_stim_connected:
                self.gui.show_error("请先连接刺激器")
                return
            
            # 获取刺激参数
            ch1_intensity = self.gui.ch1_intensity_spin.value()
            
            # 设置刺激参数
            self.stim_controller.set_intensity1(ch1_intensity)
            
            # 开启通道1刺激
            self.stim_controller.ch1_on()
            self.gui.log_status(f"已开启通道1刺激，强度: {ch1_intensity}")
        except Exception as e:
            self.gui.show_error(f"开启通道1刺激失败: {str(e)}")
    
    def on_ch1_off_clicked(self):
        """通道1关闭"""
        try:
            if not self.is_stim_connected:
                self.gui.show_error("请先连接刺激器")
                return
            
            # 关闭通道1刺激
            self.stim_controller.ch1_off()
            # 重置刺激状态，允许再次触发开环刺激
            self.stimulation_active = False
            # 清理定时器
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
            self.gui.log_status("已关闭通道1刺激")
        except Exception as e:
            self.gui.show_error(f"关闭通道1刺激失败: {str(e)}")
            # 无论如何都要重置状态
            self.stimulation_active = False
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
    
    def on_ch2_on_clicked(self):
        """通道2开启"""
        try:
            if not self.is_stim_connected:
                self.gui.show_error("请先连接刺激器")
                return
            
            # 获取刺激参数
            ch2_intensity = self.gui.ch2_intensity_spin.value()
            
            # 设置刺激参数
            self.stim_controller.set_intensity2(ch2_intensity)
            
            # 开启通道2刺激
            self.stim_controller.ch2_on()
            self.gui.log_status(f"已开启通道2刺激，强度: {ch2_intensity}")
        except Exception as e:
            self.gui.show_error(f"开启通道2刺激失败: {str(e)}")
    
    def on_ch2_off_clicked(self):
        """通道2关闭"""
        try:
            if not self.is_stim_connected:
                self.gui.show_error("请先连接刺激器")
                return
            
            # 关闭通道2刺激
            self.stim_controller.ch2_off()
            # 重置刺激状态，允许再次触发开环刺激
            self.stimulation_active = False
            # 清理定时器
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
            self.gui.log_status("已关闭通道2刺激")
        except Exception as e:
            self.gui.show_error(f"关闭通道2刺激失败: {str(e)}")
            # 无论如何都要重置状态
            self.stimulation_active = False
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
    
    def on_open_loop_toggled(self, checked):
        """开环控制开关状态改变"""
        self.open_loop_control_enabled = checked
        status = "开启" if checked else "关闭"
        self.gui.log_status(f"开环控制已{status}")
    
    def on_threshold_value_changed(self, value):
        """阈值设置改变"""
        self.eeg_threshold = value
        # 更新GUI上的阈值线
        self.gui.add_threshold_line(value)
        self.gui.log_status(f"EEG信号阈值已设置为: {value}")
    
    def trigger_stimulation(self):
        """触发电刺激并启动10秒定时器"""
        try:
            if not self.is_stim_connected:
                self.gui.log_status("开环控制: 刺激器未连接，无法触发刺激")
                return
            
            # 确保前一个定时器已停止和清理
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
            
            # 设置强度为1
            self.stim_controller.set_intensity1(1)
            self.stim_controller.set_intensity2(1)
            
            # 开启双通道刺激
            self.stim_controller.ch1_on()
            self.stim_controller.ch2_on()
            
            self.stimulation_active = True
            self.gui.log_status("开环控制: 检测到EEG信号超过阈值，触发10秒电刺激")
            
            # 使用threading.Timer代替QTimer，避免Qt事件循环问题
            import threading
            self.stimulation_timer = threading.Timer(10.0, self.stop_stimulation)
            self.stimulation_timer.start()
            self.gui.log_status(f"开环控制: 10秒定时器已启动，定时器对象: {id(self.stimulation_timer)}")
        except Exception as e:
            self.gui.log_status(f"开环控制: 触发刺激失败: {str(e)}")
            # 无论如何都要重置状态
            self.stimulation_active = False
    
    def stop_stimulation(self):
        """停止电刺激"""
        try:
            self.gui.log_status(f"开环控制: 开始执行停止刺激方法，当前状态: stimulation_active={self.stimulation_active}, timer={id(self.stimulation_timer) if self.stimulation_timer else None}")
            
            # 停止刺激 - 使用多重保障机制
            if self.is_stim_connected and self.stim_controller:
                # 1. 先尝试单独关闭每个通道
                self.stim_controller.ch1_off()
                self.stim_controller.ch2_off()
                # 2. 立即调用all_off确保所有通道都被关闭
                self.stim_controller.all_off()
                # 3. 再次调用all_off作为最后的保障
                self.stim_controller.all_off()
            
            # 重置状态标志
            self.stimulation_active = False
            
            # 清理定时器
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
            
            self.gui.log_status("开环控制: 10秒电刺激已停止，系统就绪等待下一次触发")
        except Exception as e:
            self.gui.log_status(f"开环控制: 停止刺激失败: {str(e)}")
            # 无论如何都要强制重置所有状态
            self.stimulation_active = False
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
    
    def on_stim_stop_clicked(self):
        """停止所有刺激"""
        try:
            if self.is_stim_connected and self.stim_controller:
                self.stim_controller.all_off()
                
            # 重置刺激状态，允许再次触发开环刺激
            self.stimulation_active = False
            
            # 清理定时器 - 使用threading.Timer的cancel方法
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
            
            self.gui.log_status("已停止所有刺激，开环控制状态已重置")
        except Exception as e:
            self.gui.show_error(f"停止刺激失败: {str(e)}")
            # 无论如何都要重置状态
            self.stimulation_active = False
            if self.stimulation_timer is not None:
                self.stimulation_timer.cancel()
                self.stimulation_timer = None
    
    def load_edf_file(self, file_path):
        """加载EDF文件"""
        try:
            import mne
            # 使用MNE库读取EDF文件
            raw = mne.io.read_raw_edf(file_path, preload=True)
            
            # 获取数据信息
            self.edf_data = raw.get_data()
            self.edf_sample_rate = raw.info['sfreq']
            self.edf_num_channels = raw.info['nchan']
            self.edf_num_samples = raw.n_times
            self.edf_current_sample = 0
            
            # 更新GUI状态
            self.gui.update_edf_controls(True)
            self.gui.log_status(f"成功加载EDF文件: {file_path}")
            self.gui.log_status(f"EDF文件信息: {self.edf_num_channels}通道, {self.edf_sample_rate}Hz采样率, {self.edf_num_samples}个样本")
            
            return True
        except Exception as e:
            self.gui.show_error(f"加载EDF文件失败: {str(e)}")
            self.gui.log_status(f"加载EDF文件失败: {str(e)}")
            return False
    
    def play_edf_data(self):
        """播放EDF数据"""
        if self.edf_data is None:
            self.gui.show_error("请先加载EDF文件")
            return
        
        # 设置播放速度
        self.edf_playback_speed = self.gui.speed_spin.value()
        
        # 计算每帧播放的时间间隔（毫秒）
        frame_interval = int(1000 / (self.edf_sample_rate * self.edf_playback_speed))
        
        # 创建并启动播放定时器
        self.edf_playing = True
        self.edf_paused = False
        
        # 使用QTimer进行EDF播放
        self.edf_playback_timer = QTimer()
        self.edf_playback_timer.timeout.connect(self._edf_playback_loop)
        self.edf_playback_timer.start(frame_interval)
    
    def pause_edf_data(self):
        """暂停EDF播放"""
        if self.edf_playing and self.edf_playback_timer:
            self.edf_playing = False
            self.edf_paused = True
            self.edf_playback_timer.stop()
    
    def stop_edf_data(self):
        """停止EDF播放"""
        self.edf_playing = False
        self.edf_paused = False
        self.edf_current_sample = 0
        
        if self.edf_playback_timer:
            self.edf_playback_timer.stop()
            self.edf_playback_timer = None
        
        # 重置GUI状态
        self.gui.update_edf_controls(True)
        self.gui.update_edf_progress(0)
    
    def _edf_playback_loop(self):
        """EDF播放循环"""
        if not self.edf_playing or self.edf_current_sample >= self.edf_num_samples:
            self.stop_edf_data()
            self.gui.log_status("EDF数据播放完毕")
            return
        
        # 获取当前样本数据
        sample_data = self.edf_data[0, self.edf_current_sample]  # 只取第一通道
        
        # 添加数据到GUI
        self.gui.add_raw_data(int(sample_data))
        
        # 更新实时缓冲区
        self.real_time_buffer.append(int(sample_data))
        if len(self.real_time_buffer) > self.real_time_buffer_size:
            self.real_time_buffer.pop(0)
        
        # 实时频带提取
        self.band_extraction_counter += 1
        if self.band_extraction_counter >= self.band_extraction_interval and len(self.real_time_buffer) >= self.real_time_buffer_size:
            self.band_extraction_counter = 0
            
            # 转换为numpy数组并预处理
            buffer_array = np.array(self.real_time_buffer).reshape(-1, 1)
            
            # 提取频带波形
            bandwaveforms = self.preprocessor.extract_bandwaveforms(buffer_array)
            
            # 获取最新的频带数据并发送到GUI
            for band, waveform in bandwaveforms.items():
                latest_value = waveform[-1, 0]
                self.gui.add_band_data(band, latest_value)
        
        # 更新进度条
        progress = int((self.edf_current_sample / self.edf_num_samples) * 100)
        self.gui.update_edf_progress(progress)
        
        # 前进到下一个样本
        self.edf_current_sample += 1
    
    def run(self):
        """运行系统"""
        self.gui.show()
        return app.exec_()

if __name__ == "__main__":
    # 创建Qt应用
    app = QApplication(sys.argv)
    
    # 创建并运行EEG系统
    eeg_system = EEGSystem()
    sys.exit(eeg_system.run())