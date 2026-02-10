import numpy as np
from scipy import signal
import mne
import pyedflib

class EEGDataPreprocessor:
    def __init__(self, sample_rate=512):
        self.sample_rate = sample_rate
        self.channels = [f'EEG{i+1}' for i in range(1)]  # 默认1通道
        
        # 频带定义
        self.frequency_bands = {
            'delta': (0.5, 4.0),
            'theta': (4.0, 8.0),
            'alpha': (8.0, 13.0),
            'mu1': (8.0, 10.0),
            'mu2': (10.0, 13.0),
            'low_beta': (13.0, 20.0),
            'high_beta': (20.0, 30.0),
            'low_gamma': (30.0, 60.0),
            'high_gamma': (60.0, 100.0)
        }
    
    def set_sample_rate(self, sample_rate):
        """设置采样率"""
        self.sample_rate = sample_rate
    
    def set_channels(self, channels):
        """设置通道名称"""
        self.channels = channels
    
    def apply_bandpass_filter(self, data, low_freq=1.0, high_freq=50.0, order=4):
        """应用带通滤波器，保留指定频率范围内的信号"""
        nyquist = 0.5 * self.sample_rate
        low = low_freq / nyquist
        high = high_freq / nyquist
        b, a = signal.butter(order, [low, high], btype='band')
        return signal.filtfilt(b, a, data, axis=0)
    
    def apply_lowpass_filter(self, data, cutoff_freq=50.0, order=4):
        """应用低通滤波器，去除高频噪声"""
        nyquist = 0.5 * self.sample_rate
        cutoff = cutoff_freq / nyquist
        b, a = signal.butter(order, cutoff, btype='low')
        return signal.filtfilt(b, a, data, axis=0)
    
    def apply_highpass_filter(self, data, cutoff_freq=1.0, order=4):
        """应用高通滤波器，去除低频漂移"""
        nyquist = 0.5 * self.sample_rate
        cutoff = cutoff_freq / nyquist
        b, a = signal.butter(order, cutoff, btype='high')
        return signal.filtfilt(b, a, data, axis=0)
    
    def apply_notch_filter(self, data, notch_freq=50.0, quality_factor=30):
        """应用陷波滤波器，去除工频干扰（50Hz或60Hz）"""
        b, a = signal.iirnotch(notch_freq, quality_factor, self.sample_rate)
        return signal.filtfilt(b, a, data, axis=0)
    
    def remove_dc_offset(self, data):
        """移除直流偏移"""
        return data - np.mean(data, axis=0)
    
    def normalize_data(self, data):
        """归一化数据到[-1, 1]范围"""
        min_val = np.min(data, axis=0)
        max_val = np.max(data, axis=0)
        return 2 * (data - min_val) / (max_val - min_val) - 1
    
    def standardize_data(self, data):
        """标准化数据，均值为0，标准差为1"""
        mean = np.mean(data, axis=0)
        std = np.std(data, axis=0)
        return (data - mean) / std
    
    def resample_data(self, data, new_sample_rate):
        """重采样数据到新的采样率"""
        num_samples = int(len(data) * new_sample_rate / self.sample_rate)
        return signal.resample(data, num_samples, axis=0)
    
    def preprocess_single_frame(self, frame_data):
        """预处理单帧数据"""
        # 这里可以根据需要实现单帧数据的预处理
        # 对于实时处理，可能只需要简单的预处理
        return frame_data
    
    def preprocess_batch(self, batch_data, preprocess_steps=None):
        """批量预处理数据，支持自定义预处理步骤"""
        if preprocess_steps is None:
            # 默认预处理步骤
            preprocess_steps = [
                self.remove_dc_offset,
                self.apply_notch_filter,
                self.apply_bandpass_filter
            ]
        
        processed_data = batch_data.copy()
        for step in preprocess_steps:
            processed_data = step(processed_data)
        
        return processed_data
    
    def mne_remove_powerline_noise(self, data, powerline_freq=50.0):
        """使用MNE库去除工频噪声"""
        # 创建MNE Raw对象
        info = mne.create_info(ch_names=self.channels, sfreq=self.sample_rate, ch_types=['eeg']*len(self.channels))
        raw = mne.io.RawArray(data.T, info)
        
        # 应用陷波滤波器去除50Hz噪声
        raw.notch_filter(freqs=powerline_freq, picks='eeg')
        
        return raw.get_data().T
    
    def extract_frequency_bands(self, data):
        """提取不同频率带的EEG信号"""
        # 创建MNE Raw对象
        info = mne.create_info(ch_names=self.channels, sfreq=self.sample_rate, ch_types=['eeg']*len(self.channels))
        raw = mne.io.RawArray(data.T, info)
        
        # 使用Welch方法计算功率谱密度
        psds, freqs = mne.time_frequency.psd_array_welch(
            raw.get_data(),
            sfreq=self.sample_rate,
            fmin=0.5,
            fmax=50.0,
            n_fft=int(self.sample_rate * 2),
            n_overlap=int(self.sample_rate * 0.5)
        )
        
        # 计算各频带的平均功率
        bandpowers = {}
        for band, (low, high) in self.frequency_bands.items():
            # 找到频带对应的索引
            idx = np.logical_and(freqs >= low, freqs <= high)
            # 计算平均功率
            bandpowers[band] = np.mean(psds[:, idx], axis=1)
        
        return bandpowers
    
    def extract_bandwaveforms(self, data):
        """提取各频带的波形"""
        bandwaveforms = {}
        
        for band, (low, high) in self.frequency_bands.items():
            # 应用带通滤波器提取特定频带
            filtered_data = self.apply_bandpass_filter(data, low_freq=low, high_freq=high, order=4)
            bandwaveforms[band] = filtered_data
        
        return bandwaveforms
    
    def save_as_eeg_format(self, data, filename, start_time=None):
        """保存为标准EEG格式（.edf），使用pyedflib确保所有字段符合8字符限制"""
        # EDF格式要求通道名称不超过8个字符
        edf_channels = [ch[:8] for ch in self.channels]  # 截断通道名称
        
        # 1. 首先将数据转换为float类型
        data_float = data.astype(float).copy()
        
        # 2. 应用数据缩放，确保数据范围在合理范围内
        # 对于EDF格式，我们将数据缩放到-900到900μV，这个范围的字符串表示符合8字符限制
        max_val = np.max(np.abs(data_float))
        if max_val > 0:  # 避免除以零
            scale_factor = 900 / max_val  # 缩放到-900到900，留有余地
            data_float *= scale_factor
        
        # 3. 确保所有数据点都在-900到900范围内
        data_float = np.clip(data_float, -900, 900)
        
        # 4. 使用pyedflib创建EDF文件，精确控制所有字段
        # 创建通道信息列表，每个通道包含完整的配置
        channel_info = []
        for ch_name in edf_channels:
            ch_dict = {
                'label': ch_name,  # 通道名称，已确保不超过8个字符
                'dimension': 'uV',  # 单位，符合EDF要求
                'sample_frequency': self.sample_rate,  # 采样率，使用正确的参数名
                'physical_min': -900.0,  # 物理最小值，字符串表示为"-900.0"，长度6
                'physical_max': 900.0,  # 物理最大值，字符串表示为"900.0"，长度5
                'digital_min': -32768,  # 数字最小值，适合16位ADC
                'digital_max': 32767,  # 数字最大值，适合16位ADC
                'transducer': '',  # 传感器类型，留空
                'prefilter': ''  # 滤波器设置，留空
            }
            channel_info.append(ch_dict)
        
        # 使用pyedflib创建EDF文件
        with pyedflib.EdfWriter(filename, len(edf_channels), file_type=pyedflib.FILETYPE_EDFPLUS) as writer:
            # 设置信号头信息
            writer.setSignalHeaders(channel_info)
            
            # 写入数据，pyedflib要求数据为二维数组，形状为(n_channels, n_samples)
            # 我们的数据目前是(n_samples, n_channels)，需要转置
            data_to_write = data_float.T
            
            # 写入所有通道的数据
            for i in range(len(edf_channels)):
                writer.writePhysicalSamples(data_to_write[i])
        
        # 保存成功
        print(f"EDF文件保存成功: {filename}")
    
    def preprocess_with_mne(self, data):
        """使用MNE进行完整的预处理流程"""
        # 1. 去除直流偏移
        data = self.remove_dc_offset(data)
        
        # 2. 使用MNE去除工频噪声
        data = self.mne_remove_powerline_noise(data)
        
        # 3. 应用带通滤波器
        data = self.apply_bandpass_filter(data, low_freq=0.5, high_freq=45.0)
        
        return data