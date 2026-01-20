import sys
import os
import threading
import time
import numpy as np
import json
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QObject, pyqtSlot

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
        
        # 数据采集线程
        self.acquisition_thread = None
        
        # 实时频带提取相关
        self.real_time_buffer = []
        self.real_time_buffer_size = 512  # 1秒数据用于实时频带提取（512Hz采样率）
        self.band_extraction_counter = 0
        self.band_extraction_interval = 100  # 每100个数据点提取一次频带
    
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
        # 解析数据
        parsed_frames = self.eeg_parser.parse_data(raw_data)
        
        # 处理解析后的数据
        for frame in parsed_frames:
            # 实时显示数据 - 适应TGAM解析器的数据格式
            display_str = f"原始波形: {frame['raw_wave']} | 信号质量: {frame['signal_quality']} | "
            display_str += f"心率: {frame['heart_rate']} | 时间戳: {frame['timestamp']}"
            self.gui.log_data(display_str)
            
            # 更新GUI绘图
            if frame['raw_wave'] is not None:
                # 添加原始数据到GUI
                self.gui.add_raw_data(frame['raw_wave'])
                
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
            self.gui.log_status("已关闭通道1刺激")
        except Exception as e:
            self.gui.show_error(f"关闭通道1刺激失败: {str(e)}")
    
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
            self.gui.log_status("已关闭通道2刺激")
        except Exception as e:
            self.gui.show_error(f"关闭通道2刺激失败: {str(e)}")
    
    def on_stim_stop_clicked(self):
        """停止所有刺激"""
        try:
            if self.is_stim_connected and self.stim_controller:
                self.stim_controller.all_off()
                self.gui.log_status("已停止所有刺激")
        except Exception as e:
            self.gui.show_error(f"停止刺激失败: {str(e)}")
    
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