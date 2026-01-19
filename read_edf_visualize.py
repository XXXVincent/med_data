#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
读取、解析和可视化EDF格式EEG数据
使用示例：python read_edf_visualize.py <edf_file_path>
"""

import numpy as np
import matplotlib.pyplot as plt
import mne
import sys
import os

# 设置中文显示和字体
# 使用支持希腊字母的字体，避免μ符号显示问题
plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']  # 支持中文和希腊字母的字体
plt.rcParams['axes.unicode_minus'] = False  # 用来正常显示负号
plt.rcParams['figure.autolayout'] = True  # 自动调整布局，减少tight_layout警告

def read_edf_file(edf_path):
    """
    读取EDF文件
    
    参数:
        edf_path: EDF文件路径
    
    返回:
        raw: MNE Raw对象，包含EEG数据
        info: 数据基本信息
    """
    print(f"正在读取EDF文件: {edf_path}")
    
    # 检查文件是否存在
    if not os.path.exists(edf_path):
        print(f"错误: 文件不存在: {edf_path}")
        sys.exit(1)
    
    try:
        # 使用MNE读取EDF文件
        raw = mne.io.read_raw_edf(edf_path, preload=True)
        print(f"成功读取EDF文件: {edf_path}")
        print(f"数据信息: {raw.info}")
        return raw
    except Exception as e:
        print(f"读取EDF文件失败: {str(e)}")
        sys.exit(1)

def plot_raw_waveform(raw, duration=10, start=0):
    """
    绘制原始EEG波形
    
    参数:
        raw: MNE Raw对象
        duration: 绘制时长（秒）
        start: 起始时间（秒）
    """
    print(f"\n绘制原始EEG波形，时长: {duration}秒，起始时间: {start}秒")
    
    # 创建绘图窗口
    fig = plt.figure(figsize=(15, 10))
    
    # 绘制原始波形
    raw.plot(duration=duration, start=start, n_channels=len(raw.ch_names), 
             scalings='auto', title='原始EEG波形', show=False)
    
    plt.tight_layout()
    plt.show()

def plot_power_spectral_density(raw):
    """
    绘制功率谱密度(PSD)
    
    参数:
        raw: MNE Raw对象
    """
    print("\n绘制功率谱密度(PSD)")
    
    # 创建绘图窗口
    fig, axes = plt.subplots(2, 1, figsize=(15, 10))
    
    # 绘制所有通道的PSD
    raw.compute_psd(fmax=50).plot(axes=axes[0], show=False)
    axes[0].set_title('所有通道功率谱密度')
    
    # 绘制平均PSD
    raw.compute_psd(fmax=50).plot(average=True, axes=axes[1], show=False)
    axes[1].set_title('平均功率谱密度')
    
    plt.tight_layout()
    plt.show()

def plot_frequency_bands(raw):
    """
    提取并绘制频率带功率
    
    参数:
        raw: MNE Raw对象
    """
    print("\n提取并绘制频率带功率")
    
    # 定义频率带
    frequency_bands = {
        'delta': (0.5, 4.0),
        'theta': (4.0, 8.0),
        'alpha': (8.0, 13.0),
        'beta': (13.0, 30.0),
        'gamma': (30.0, 45.0)
    }
    
    # 计算PSD
    # 获取信号长度
    n_times = raw.get_data().shape[1]
    
    # 确保n_fft不大于信号长度，避免ValueError
    # 对于短信号，使用信号长度作为n_fft
    n_fft = min(int(raw.info['sfreq'] * 2), n_times)
    
    # 设置n_per_seg参数，确保PSD计算正常进行
    n_per_seg = n_fft
    n_overlap = int(n_per_seg * 0.75)  # 75%重叠
    
    psds, freqs = mne.time_frequency.psd_array_welch(
        raw.get_data(),
        sfreq=raw.info['sfreq'],
        fmin=0.5,
        fmax=50.0,
        n_fft=n_fft,
        n_per_seg=n_per_seg,
        n_overlap=n_overlap
    )
    
    # 计算各频带的平均功率
    bandpowers = {}
    for band, (low, high) in frequency_bands.items():
        idx = np.logical_and(freqs >= low, freqs <= high)
        bandpowers[band] = np.mean(psds[:, idx], axis=1)
    
    # 创建绘图窗口
    fig, axes = plt.subplots(2, 1, figsize=(15, 12))
    
    # 绘制各通道的频带功率
    channel_names = raw.ch_names
    band_names = list(frequency_bands.keys())
    
    # 柱状图绘制
    x = np.arange(len(channel_names))
    width = 0.15
    
    for i, band in enumerate(band_names):
        ax = axes[0]
        ax.bar(x + i * width, bandpowers[band], width, label=band)
    
    ax.set_xlabel('通道')
    ax.set_ylabel('功率')
    ax.set_title('各通道频带功率')
    ax.set_xticks(x + width * 2)
    ax.set_xticklabels(channel_names, rotation=45)
    ax.legend()
    
    # 绘制平均频带功率
    ax = axes[1]
    avg_bandpowers = [np.mean(bandpowers[band]) for band in band_names]
    ax.bar(band_names, avg_bandpowers)
    ax.set_xlabel('频带')
    ax.set_ylabel('平均功率')
    ax.set_title('平均频带功率')
    
    # 在柱状图上显示数值
    for i, v in enumerate(avg_bandpowers):
        ax.text(i, v + 0.01, f'{v:.2f}', ha='center', va='bottom')
    
    plt.tight_layout()
    plt.show()
    
    return bandpowers

def plot_topomap(raw):
    """
    绘制脑电拓扑图
    
    参数:
        raw: MNE Raw对象
    """
    print("\n绘制脑电拓扑图")
    
    try:
        # 检查通道数量，至少需要2个通道才能绘制拓扑图
        if len(raw.ch_names) < 2:
            print("错误: 绘制拓扑图需要至少2个通道")
            print(f"当前只有 {len(raw.ch_names)} 个通道")
            return
        
        # 检查是否有通道位置信息
        if not any('loc' in ch and len(ch['loc']) > 0 for ch in raw.info['chs']):
            print("错误: 没有通道位置信息，无法绘制拓扑图")
            return
        
        # 计算平均参考
        raw_avg_ref = raw.copy().set_eeg_reference('average', projection=True)
        
        # 使用正确的方法绘制拓扑图
        # 注意：对于Raw对象，应该使用mne.viz.plot_topomap函数，而不是raw.plot_topomap
        # 获取数据
        data, times = raw_avg_ref.get_data(return_times=True)
        
        # 选择几个时间点进行绘制
        n_times = min(4, len(times))  # 最多绘制4个时间点
        selected_times = np.linspace(0, len(times)-1, n_times, dtype=int)
        
        # 创建绘图窗口
        fig, axes = plt.subplots(1, n_times, figsize=(15, 4))
        
        # 绘制拓扑图
        for i, time_idx in enumerate(selected_times):
            ax = axes[i] if n_times > 1 else axes
            mne.viz.plot_topomap(data[:, time_idx], raw_avg_ref.info, axes=ax, 
                               show=False, ch_type='eeg', 
                               title=f'时间: {times[time_idx]:.2f}s')
        
        plt.suptitle('脑电拓扑图', fontsize=16)
        plt.tight_layout()
        plt.show()
    except Exception as e:
        print(f"绘制拓扑图失败: {str(e)}")
        print("可能是因为通道数量不足或没有通道位置信息")

def main(edf_path):
    """
    主函数
    
    参数:
        edf_path: EDF文件路径
    """
    print("EEG数据读取、解析和可视化")
    print("=" * 50)
    
    # 1. 读取EDF文件
    raw = read_edf_file(edf_path)
    
    # 2. 显示数据基本信息
    print("\n" + "=" * 50)
    print("数据基本信息:")
    print(f"采样率: {raw.info['sfreq']} Hz")
    print(f"通道数量: {len(raw.ch_names)}")
    print(f"通道名称: {raw.ch_names}")
    print(f"数据时长: {raw.times[-1]:.2f} 秒")
    print(f"总样本数: {raw.n_times}")
    
    # 3. 绘制原始波形
    plot_raw_waveform(raw, duration=5, start=0)
    
    # 4. 绘制功率谱密度
    plot_power_spectral_density(raw)
    
    # 5. 提取并绘制频率带功率
    bandpowers = plot_frequency_bands(raw)
    
    # 6. 绘制脑电拓扑图（如果有通道位置信息）
    plot_topomap(raw)
    
    print("\n" + "=" * 50)
    print("EEG数据可视化完成")

if __name__ == "__main__":
    # 检查命令行参数
    if len(sys.argv) > 1:
        edf_path = sys.argv[1]
    else:
        # 默认使用用户提供的EDF文件路径
        edf_path = "D:\medbot\data_system\data\eeg_20260117_103109.edf"
    
    main(edf_path)
