import sys
import os
import pyqtgraph as pg
import numpy as np
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QLabel, QPushButton, QComboBox, QLineEdit, QFileDialog, 
    QDateTimeEdit, QGroupBox, QGridLayout, QTextEdit, QProgressBar,
    QSpinBox, QCheckBox
)
from PyQt5.QtCore import Qt, QDateTime, QTimer, pyqtSignal
from PyQt5.QtGui import QFont
from PyQt5.QtCore import Qt

class EEGGUI(QMainWindow):
    # 定义信号
    start_acquisition = pyqtSignal(dict)
    stop_acquisition = pyqtSignal()
    save_data = pyqtSignal(str)
    connect_serial = pyqtSignal(str, int)
    disconnect_serial = pyqtSignal()
    # 电刺激相关信号
    connect_stimulator = pyqtSignal(str)
    disconnect_stimulator = pyqtSignal()
    ch1_on = pyqtSignal()
    ch1_off = pyqtSignal()
    ch2_on = pyqtSignal()
    ch2_off = pyqtSignal()
    stop_all_stimulation = pyqtSignal()
    # 开环控制相关信号
    open_loop_control_toggled = pyqtSignal(bool)
    threshold_value_changed = pyqtSignal(int)
    # EDF播放相关信号
    load_edf_file = pyqtSignal(str)
    play_edf = pyqtSignal()
    pause_edf = pyqtSignal()
    stop_edf = pyqtSignal()
    seek_edf = pyqtSignal(int)
    # 用于线程安全的GUI更新
    update_data_log = pyqtSignal(str)
    update_status_log = pyqtSignal(str)
    update_raw_wave = pyqtSignal(int)
    update_signal_quality = pyqtSignal(int)
    # 频带信号
    update_delta = pyqtSignal(float)
    update_theta = pyqtSignal(float)
    update_alpha = pyqtSignal(float)
    update_beta = pyqtSignal(float)
    update_gamma = pyqtSignal(float)
    
    def __init__(self):
        super().__init__()
        self.setWindowTitle("EEG脑电信号采集系统")
        self.setGeometry(100, 100, 1200, 900)
        
        # 初始化波形绘制相关变量
        self.sample_rate = 250  # 采样率
        self.buffer_size = 1000  # 增加显示的数据点数，显示4秒数据
        
        # 原始波形和信号质量缓冲区
        self.raw_wave_buffer = np.zeros(self.buffer_size)  # 原始波形数据缓冲区
        self.signal_quality_buffer = np.zeros(self.buffer_size)  # 信号质量缓冲区
        
        # 频带缓冲区
        self.frequency_bands = {
            'delta': (0.5, 4.0),
            'theta': (4.0, 8.0),
            'alpha': (8.0, 13.0),
            'beta': (13.0, 30.0),
            'gamma': (30.0, 45.0)
        }
        
        # 初始化各频带数据缓冲区
        self.band_buffers = {}
        for band in self.frequency_bands.keys():
            self.band_buffers[band] = np.zeros(self.buffer_size)
        
        # 初始化频带Y轴范围（根据频带特性调整）
        self.band_y_ranges = {
            'delta': (-100, 100),
            'theta': (-150, 150),
            'alpha': (-200, 200),
            'beta': (-300, 300),
            'gamma': (-400, 400)
        }
        
        # 频带功率数值显示 - 提前初始化，确保在setup_plots中可用
        self.band_power_labels = {}
        
        # 柱状图相关初始化
        self.band_power_values = {band: 0.0 for band in self.frequency_bands.keys()}
        self.band_colors = {
            'delta': (139, 69, 19),  # 棕色
            'theta': (0, 128, 0),     # 深绿色
            'alpha': (0, 0, 255),     # 蓝色
            'beta': (128, 0, 128),    # 紫色
            'gamma': (255, 0, 0)      # 红色
        }
        
        # 初始化UI
        self.setup_ui()
        self.setup_plots()  # 设置绘图组件，包括柱状图
        
        # 连接信号槽（确保线程安全）
        self.update_data_log.connect(self._log_data_slot)
        self.update_status_log.connect(self._log_status_slot)
        self.update_raw_wave.connect(self._add_raw_data_slot)
        self.update_signal_quality.connect(self._add_signal_quality_slot)
        
        # 连接频带信号
        self.update_delta.connect(self._add_delta_slot)
        self.update_theta.connect(self._add_theta_slot)
        self.update_alpha.connect(self._add_alpha_slot)
        self.update_beta.connect(self._add_beta_slot)
        self.update_gamma.connect(self._add_gamma_slot)
        
        self.update_serial_ports()
        self.setup_timer()
        
        # 初始化绘图数据
        self.plot_update_timer = QTimer()
        self.plot_update_timer.timeout.connect(self.update_plots)
        self.plot_update_timer.start(100)  # 降低更新频率到10Hz，减少CPU占用
        
        # 柱状图更新定时器
        self.bar_update_timer = QTimer()
        self.bar_update_timer.timeout.connect(self.update_bars)
        self.bar_update_timer.start(500)  # 每500ms更新一次柱状图
    
    def setup_ui(self):
        """设置界面布局"""
        # 创建中央部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 主布局
        main_layout = QVBoxLayout(central_widget)
        
        # 1. 串口配置区域
        serial_group = QGroupBox("串口配置")
        serial_layout = QGridLayout()
        
        serial_layout.addWidget(QLabel("串口:"), 0, 0)
        self.serial_combo = QComboBox()
        serial_layout.addWidget(self.serial_combo, 0, 1)
        
        self.refresh_serial_btn = QPushButton("刷新")
        self.refresh_serial_btn.clicked.connect(self.update_serial_ports)
        serial_layout.addWidget(self.refresh_serial_btn, 0, 2)
        
        serial_layout.addWidget(QLabel("波特率:"), 1, 0)
        self.baudrate_combo = QComboBox()
        self.baudrate_combo.addItems(["9600", "19200", "38400", "57600", "115200"])
        self.baudrate_combo.setCurrentText("115200")
        serial_layout.addWidget(self.baudrate_combo, 1, 1)
        
        self.connect_btn = QPushButton("连接")
        self.connect_btn.clicked.connect(self.on_connect_clicked)
        self.disconnect_btn = QPushButton("断开")
        self.disconnect_btn.clicked.connect(self.on_disconnect_clicked)
        self.disconnect_btn.setEnabled(False)
        
        serial_layout.addWidget(self.connect_btn, 1, 2)
        serial_layout.addWidget(self.disconnect_btn, 1, 3)
        
        serial_group.setLayout(serial_layout)
        main_layout.addWidget(serial_group)
        
        # 2. 采集配置区域
        acquisition_group = QGroupBox("采集配置")
        acquisition_layout = QGridLayout()
        
        # 保存目录
        acquisition_layout.addWidget(QLabel("保存目录:"), 0, 0)
        self.save_dir_edit = QLineEdit()
        self.save_dir_edit.setText(os.path.join(os.getcwd(), "data"))
        acquisition_layout.addWidget(self.save_dir_edit, 0, 1)
        
        self.browse_btn = QPushButton("浏览")
        self.browse_btn.clicked.connect(self.on_browse_clicked)
        acquisition_layout.addWidget(self.browse_btn, 0, 2)
        
        acquisition_group.setLayout(acquisition_layout)
        main_layout.addWidget(acquisition_group)
        
        # 3. EDF播放控制区域
        edf_group = QGroupBox("EDF文件播放")
        edf_layout = QGridLayout()
        
        # EDF文件选择
        edf_layout.addWidget(QLabel("EDF文件:"), 0, 0)
        self.edf_file_edit = QLineEdit()
        edf_layout.addWidget(self.edf_file_edit, 0, 1)
        
        self.edf_browse_btn = QPushButton("浏览")
        self.edf_browse_btn.clicked.connect(self.on_edf_browse_clicked)
        edf_layout.addWidget(self.edf_browse_btn, 0, 2)
        
        self.load_edf_btn = QPushButton("加载EDF")
        self.load_edf_btn.clicked.connect(self.on_load_edf_clicked)
        edf_layout.addWidget(self.load_edf_btn, 0, 3)
        
        # 播放控制按钮
        self.play_btn = QPushButton("播放")
        self.play_btn.clicked.connect(self.on_play_clicked)
        self.play_btn.setEnabled(False)
        edf_layout.addWidget(self.play_btn, 1, 0)
        
        self.pause_btn = QPushButton("暂停")
        self.pause_btn.clicked.connect(self.on_pause_clicked)
        self.pause_btn.setEnabled(False)
        edf_layout.addWidget(self.pause_btn, 1, 1)
        
        self.stop_btn = QPushButton("停止")
        self.stop_btn.clicked.connect(self.on_stop_edf_clicked)
        self.stop_btn.setEnabled(False)
        edf_layout.addWidget(self.stop_btn, 1, 2)
        
        # 播放进度条
        self.edf_progress = QProgressBar()
        edf_layout.addWidget(self.edf_progress, 2, 0, 1, 4)
        
        # 播放速度控制
        edf_layout.addWidget(QLabel("播放速度:"), 3, 0)
        self.speed_spin = QSpinBox()
        self.speed_spin.setRange(1, 10)
        self.speed_spin.setValue(1)
        self.speed_spin.setSuffix("x")
        edf_layout.addWidget(self.speed_spin, 3, 1)
        
        edf_group.setLayout(edf_layout)
        main_layout.addWidget(edf_group)
        
        # 4. 控制按钮区域
        control_layout = QHBoxLayout()
        
        self.start_btn = QPushButton("开始采集")
        self.start_btn.clicked.connect(self.on_start_clicked)
        self.start_btn.setEnabled(False)
        control_layout.addWidget(self.start_btn)
        
        self.stop_acq_btn = QPushButton("停止采集")
        self.stop_acq_btn.clicked.connect(self.on_stop_clicked)
        self.stop_acq_btn.setEnabled(False)
        control_layout.addWidget(self.stop_acq_btn)
        
        self.save_btn = QPushButton("保存数据")
        self.save_btn.clicked.connect(self.on_save_clicked)
        self.save_btn.setEnabled(False)
        control_layout.addWidget(self.save_btn)
        
        main_layout.addLayout(control_layout)
        
        # 4. 数据显示区域
        data_group = QGroupBox("数据显示")
        data_layout = QVBoxLayout()
        
        # 原始波形绘图区域
        self.plot_widget = None  # 将在setup_plot中初始化
        self.plot_layout = QVBoxLayout()
        data_layout.addLayout(self.plot_layout)
        
        # 文本数据显示
        self.data_display = QTextEdit()
        self.data_display.setReadOnly(True)
        self.data_display.setMaximumHeight(100)
        data_layout.addWidget(self.data_display)
        
        # 进度条
        self.progress_bar = QProgressBar()
        data_layout.addWidget(self.progress_bar)
        
        data_group.setLayout(data_layout)
        main_layout.addWidget(data_group)
        
        # 5. 电刺激控制区域
        stimulation_group = QGroupBox("电刺激控制")
        stimulation_layout = QGridLayout()
        
        # 电刺激串口设置
        stimulation_layout.addWidget(QLabel("刺激端口:"), 0, 0)
        self.stim_port_combo = QComboBox()
        stimulation_layout.addWidget(self.stim_port_combo, 0, 1)
        
        self.stim_connect_btn = QPushButton("连接刺激器")
        self.stim_connect_btn.clicked.connect(self.on_stim_connect_clicked)
        stimulation_layout.addWidget(self.stim_connect_btn, 0, 2)
        
        self.stim_disconnect_btn = QPushButton("断开刺激器")
        self.stim_disconnect_btn.clicked.connect(self.on_stim_disconnect_clicked)
        self.stim_disconnect_btn.setEnabled(False)
        stimulation_layout.addWidget(self.stim_disconnect_btn, 0, 3)
        
        # 刺激器状态显示
        self.stim_status = QLabel("刺激器未连接")
        self.stim_status.setStyleSheet("color: red")
        stimulation_layout.addWidget(self.stim_status, 0, 4, 1, 2)
        
        # 通道1控制
        stimulation_layout.addWidget(QLabel("通道1强度:"), 1, 0)
        self.ch1_intensity_spin = QSpinBox()
        self.ch1_intensity_spin.setRange(0, 255)
        self.ch1_intensity_spin.setValue(20)
        stimulation_layout.addWidget(self.ch1_intensity_spin, 1, 1)
        
        # 通道1开关按钮
        self.ch1_on_btn = QPushButton("通道1开")
        self.ch1_on_btn.clicked.connect(self.on_ch1_on_clicked)
        self.ch1_on_btn.setEnabled(False)
        stimulation_layout.addWidget(self.ch1_on_btn, 1, 2)
        
        self.ch1_off_btn = QPushButton("通道1关")
        self.ch1_off_btn.clicked.connect(self.on_ch1_off_clicked)
        self.ch1_off_btn.setEnabled(False)
        stimulation_layout.addWidget(self.ch1_off_btn, 1, 3)
        
        # 通道2控制
        stimulation_layout.addWidget(QLabel("通道2强度:"), 2, 0)
        self.ch2_intensity_spin = QSpinBox()
        self.ch2_intensity_spin.setRange(0, 255)
        self.ch2_intensity_spin.setValue(40)
        stimulation_layout.addWidget(self.ch2_intensity_spin, 2, 1)
        
        # 通道2开关按钮
        self.ch2_on_btn = QPushButton("通道2开")
        self.ch2_on_btn.clicked.connect(self.on_ch2_on_clicked)
        self.ch2_on_btn.setEnabled(False)
        stimulation_layout.addWidget(self.ch2_on_btn, 2, 2)
        
        self.ch2_off_btn = QPushButton("通道2关")
        self.ch2_off_btn.clicked.connect(self.on_ch2_off_clicked)
        self.ch2_off_btn.setEnabled(False)
        stimulation_layout.addWidget(self.ch2_off_btn, 2, 3)
        
        # 停止所有刺激按钮
        self.stim_stop_btn = QPushButton("停止所有刺激")
        self.stim_stop_btn.clicked.connect(self.on_stim_stop_clicked)
        self.stim_stop_btn.setEnabled(False)
        stimulation_layout.addWidget(self.stim_stop_btn, 3, 0, 1, 6)
        
        # 开环控制设置
        open_loop_group = QGroupBox("开环控制")
        open_loop_layout = QGridLayout()
        
        # 开环控制开关
        self.open_loop_checkbox = QCheckBox("启用开环控制")
        self.open_loop_checkbox.clicked.connect(self.on_open_loop_toggled)
        open_loop_layout.addWidget(self.open_loop_checkbox, 0, 0, 1, 2)
        
        # 阈值设置
        open_loop_layout.addWidget(QLabel("EEG信号阈值:"), 1, 0)
        self.threshold_spin = QSpinBox()
        self.threshold_spin.setRange(0, 2000)
        self.threshold_spin.setValue(500)
        self.threshold_spin.valueChanged.connect(self.on_threshold_changed)
        open_loop_layout.addWidget(self.threshold_spin, 1, 1)
        
        open_loop_group.setLayout(open_loop_layout)
        stimulation_layout.addWidget(open_loop_group, 4, 0, 1, 6)
        
        stimulation_group.setLayout(stimulation_layout)
        main_layout.addWidget(stimulation_group)
        
        # 7. 状态信息区域
        status_group = QGroupBox("状态信息")
        status_layout = QVBoxLayout()
        
        self.status_text = QTextEdit()
        self.status_text.setReadOnly(True)
        self.status_text.setMaximumHeight(100)
        status_layout.addWidget(self.status_text)
        
        status_group.setLayout(status_layout)
        main_layout.addWidget(status_group)
    
    def setup_plots(self):
        """设置绘图组件，包括原始波形和各频带波形"""
        # 创建原始波形绘图
        self.raw_plot_widget = pg.PlotWidget()
        self.plot_layout.addWidget(self.raw_plot_widget)
        
        # 配置原始波形绘图
        self.raw_plot_widget.setTitle("EEG原始波形")
        self.raw_plot_widget.setLabel('left', '幅值 (μV)')
        self.raw_plot_widget.setLabel('bottom', '时间 (s)')
        self.raw_plot_widget.setYRange(-2000, 2000)  # 设置Y轴范围
        # 设置PlotWidget背景色
        self.raw_plot_widget.setBackground('w')
        self.raw_plot_widget.showGrid(x=True, y=True, alpha=0.3)
        
        # 创建原始波形曲线 - 优化样式
        self.raw_wave_curve = self.raw_plot_widget.plot(
            pen=pg.mkPen(color='b', width=2, style=Qt.SolidLine),
            name='原始波形'
        )
        
        # 添加信号质量指示器
        self.signal_quality_label = pg.TextItem(
            text="信号质量: 0/255",
            anchor=(0.0, 1.0),
            color=(255, 0, 0)
        )
        # 设置字体
        self.signal_quality_label.setFont(QFont("Arial", 10, QFont.Bold))
        self.raw_plot_widget.addItem(self.signal_quality_label)
        self.signal_quality_label.setPos(0, self.raw_plot_widget.viewRange()[1][1])
        
        # 创建频带功率柱状图
        self.band_bar_widget = pg.PlotWidget()
        self.plot_layout.addWidget(self.band_bar_widget)
        
        # 配置柱状图
        self.band_bar_widget.setTitle("EEG频带功率")
        self.band_bar_widget.setLabel('left', '功率 (μV²)')
        self.band_bar_widget.setLabel('bottom', '频带')
        self.band_bar_widget.setYRange(0, 1000)  # 初始Y轴范围
        self.band_bar_widget.setBackground('w')
        self.band_bar_widget.showGrid(x=True, y=True, alpha=0.3)
        
        # 准备柱状图数据
        self.band_names = list(self.frequency_bands.keys())
        self.band_positions = np.arange(len(self.band_names))
        self.bar_width = 0.6
        
        # 创建柱状图
        self.band_bars = []
        for i, band in enumerate(self.band_names):
            bar = pg.BarGraphItem(
                x=[self.band_positions[i]],
                height=[0],
                width=self.bar_width,
                brush=self.band_colors[band],
                pen=pg.mkPen(color='k', width=1)
            )
            self.band_bar_widget.addItem(bar)
            self.band_bars.append(bar)
        
        # 设置X轴刻度和标签
        self.band_bar_widget.setXRange(-0.5, len(self.band_names)-0.5)
        self.band_bar_widget.getAxis('bottom').setTicks([list(zip(self.band_positions, self.band_names))])
        
        # 添加数值标签到柱状图
        self.band_bar_labels = []
        for i, band in enumerate(self.band_names):
            label = pg.TextItem(
                text="0.0",
                anchor=(0.5, 1.0),
                color='black'
            )
            # 设置字体大小
            label.setFont(QFont("Arial", 10, QFont.Bold))
            self.band_bar_widget.addItem(label)
            self.band_bar_labels.append(label)
            # 初始位置设置
            label.setPos(self.band_positions[i], 0)
        
        
    
    def setup_stimulation_visualization(self):
        """设置刺激波形和强度可视化"""
        # 初始化刺激波形曲线
        self.stim_waveform_curve = self.stim_waveform_widget.plot(
            pen=pg.mkPen(color='b', width=2),
            name='刺激波形'
        )
        
        # 初始化通道1强度曲线
        self.ch1_intensity_curve = self.ch1_intensity_display.plot(
            pen=pg.mkPen(color='r', width=2),
            name='通道1强度'
        )
        
        # 初始化通道2强度曲线
        self.ch2_intensity_curve = self.ch2_intensity_display.plot(
            pen=pg.mkPen(color='g', width=2),
            name='通道2强度'
        )
        
        # 初始化数据缓冲区
        self.stim_waveform_data = []
        self.ch1_intensity_data = []
        self.ch2_intensity_data = []
        self.time_data = []
        self.max_data_points = 1000  # 最大数据点数量
        
        # 模拟波形数据，用于初始显示
        self.generate_sample_stim_waveform()
    
    def generate_sample_stim_waveform(self):
        """生成示例刺激波形，用于初始显示"""
        # 生成时间轴
        time_ms = np.linspace(0, 1000, 1000)  # 1秒，1000个点
        
        # 生成示例波形（方波）
        freq = 10  # 10Hz
        waveform = np.zeros_like(time_ms)
        for i, t in enumerate(time_ms):
            if (t * freq / 1000) % 1 < 0.5:
                waveform[i] = 1.0
            else:
                waveform[i] = 0.0
        
        # 更新波形显示
        self.stim_waveform_curve.setData(time_ms, waveform)
        
        # 生成示例强度数据
        ch1_intensity = np.ones_like(time_ms) * 50  # 通道1强度50
        ch2_intensity = np.ones_like(time_ms) * 70  # 通道2强度70
        
        # 更新强度显示
        self.ch1_intensity_curve.setData(time_ms, ch1_intensity)
        self.ch2_intensity_curve.setData(time_ms, ch2_intensity)
    
    def update_stim_waveform(self, waveform_data, time_data):
        """更新刺激波形"""
        self.stim_waveform_curve.setData(time_data, waveform_data)
    
    def update_ch1_intensity(self, intensity_data, time_data):
        """更新通道1强度"""
        self.ch1_intensity_curve.setData(time_data, intensity_data)
    
    def update_ch2_intensity(self, intensity_data, time_data):
        """更新通道2强度"""
        self.ch2_intensity_curve.setData(time_data, intensity_data)
    
    def on_serial_data_received(self, data):
        """处理接收到的串口数据"""
        # 解析串口数据，更新刺激可视化
        try:
            # 记录接收到的数据
            self.log_status(f"接收到串口数据: {data}")
            
            # 如果data是bytes类型，转换为字符串
            if isinstance(data, bytes):
                data_str = data.decode('utf-8', errors='ignore')
            else:
                data_str = str(data)
            
            # 检查数据格式是否正确
            if data_str.startswith('<STATUS,') and data_str.endswith('\r\n>'):
                # 提取状态信息
                status_info = data_str[8:-3]  # 去掉<STATUS,和\r\n>
                status_parts = status_info.split(',')
                
                if len(status_parts) == 6:
                    # 解析各个参数
                    ch1_state = int(status_parts[0])
                    ch2_state = int(status_parts[1])
                    ch1_intensity = int(status_parts[2])
                    ch2_intensity = int(status_parts[3])
                    frequency = int(status_parts[4])
                    waveform_type = int(status_parts[5])
                    
                    self.log_status(f"解析状态信息 - 通道1: {'开启' if ch1_state else '关闭'}, 强度: {ch1_intensity} | 通道2: {'开启' if ch2_state else '关闭'}, 强度: {ch2_intensity} | 频率: {frequency}Hz | 波形: {waveform_type}")
                    
                    # 生成当前时间轴
                    time_ms = np.linspace(0, 1000, 1000)  # 1秒，1000个点
                    
                    # 根据波形类型生成波形
                    if waveform_type == 1:  # 方波
                        waveform = np.zeros_like(time_ms)
                        for i, t in enumerate(time_ms):
                            if (t * frequency / 1000) % 1 < 0.5:
                                waveform[i] = 1.0 if (ch1_state or ch2_state) else 0.0
                            else:
                                waveform[i] = 0.0
                    else:  # 默认方波
                        waveform = np.zeros_like(time_ms)
                        for i, t in enumerate(time_ms):
                            if (t * frequency / 1000) % 1 < 0.5:
                                waveform[i] = 1.0 if (ch1_state or ch2_state) else 0.0
                            else:
                                waveform[i] = 0.0
                    
                    # 更新波形显示
                    self.update_stim_waveform(time_ms, waveform)
                    
                    # 生成强度数据
                    ch1_intensity_data = np.ones_like(time_ms) * ch1_intensity
                    ch2_intensity_data = np.ones_like(time_ms) * ch2_intensity
                    
                    # 更新强度显示
                    self.update_ch1_intensity(time_ms, ch1_intensity_data)
                    self.update_ch2_intensity(time_ms, ch2_intensity_data)
            
        except Exception as e:
            self.log_status(f"解析串口数据失败: {str(e)}")
    
    def setup_timer(self):
        """设置定时器，用于更新界面元素"""
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_status)
        self.timer.start(1000)  # 每秒更新一次
    
    def update_serial_ports(self):
        """更新可用串口列表，包括刺激器端口"""
        from serial_comm import SerialCommunication
        serial_comm = SerialCommunication()
        ports = serial_comm.get_available_ports()
        
        # 更新EEG串口列表
        self.serial_combo.clear()
        self.serial_combo.addItems(ports)
        self.log_status(f"可用串口: {ports}")
        
        # 更新刺激器串口列表
        self.stim_port_combo.clear()
        self.stim_port_combo.addItems(ports)
        
    # 电刺激控制方法 - 发出信号
    def on_stim_connect_clicked(self):
        """连接刺激器 - 发出信号"""
        stim_port = self.stim_port_combo.currentText()
        self.connect_stimulator.emit(stim_port)
    
    def on_stim_disconnect_clicked(self):
        """断开刺激器 - 发出信号"""
        self.disconnect_stimulator.emit()
    
    def on_ch1_on_clicked(self):
        """通道1开 - 发出信号"""
        self.ch1_on.emit()
    
    def on_ch1_off_clicked(self):
        """通道1关 - 发出信号"""
        self.ch1_off.emit()
    
    def on_ch2_on_clicked(self):
        """通道2开 - 发出信号"""
        self.ch2_on.emit()
    
    def on_ch2_off_clicked(self):
        """通道2关 - 发出信号"""
        self.ch2_off.emit()
    
    def on_stim_stop_clicked(self):
        """停止所有刺激 - 发出信号"""
        self.stop_all_stimulation.emit()
    
    def on_open_loop_toggled(self, checked):
        """开环控制开关状态改变 - 发出信号"""
        self.open_loop_control_toggled.emit(checked)
    
    def on_threshold_changed(self, value):
        """阈值设置改变 - 发出信号"""
        self.threshold_value_changed.emit(value)
    
    def add_threshold_line(self, threshold_value):
        """在EEG信号图上添加或更新阈值线"""
        # 确保raw_plot_widget已初始化
        if hasattr(self, 'raw_plot_widget'):
            # 如果阈值线不存在，创建它
            if not hasattr(self, 'threshold_line') or self.threshold_line is None:
                # 移除所有已存在的InfiniteLine对象（阈值线）
                for item in list(self.raw_plot_widget.items()):
                    if isinstance(item, pg.InfiniteLine):
                        self.raw_plot_widget.removeItem(item)
                # 创建新的阈值线
                self.threshold_line = pg.InfiniteLine(
                    pos=threshold_value,
                    angle=0,
                    pen=pg.mkPen(color='r', width=2, style=Qt.DashLine),
                    name='threshold_line',
                    label=f'阈值: {threshold_value}',
                    labelOpts={'position': 0.95, 'color': 'r'}
                )
                self.raw_plot_widget.addItem(self.threshold_line)
            else:
                # 仅当阈值值改变时才更新阈值线
                if self.threshold_line.pos() != threshold_value:
                    self.threshold_line.setPos(threshold_value)
                    self.threshold_line.setLabel(f'阈值: {threshold_value}')
    
    def update_stimulation_status(self, is_connected):
        """更新刺激器连接状态"""
        if is_connected:
            self.stim_connect_btn.setEnabled(False)
            self.stim_disconnect_btn.setEnabled(True)
            self.ch1_on_btn.setEnabled(True)
            self.ch1_off_btn.setEnabled(True)
            self.ch2_on_btn.setEnabled(True)
            self.ch2_off_btn.setEnabled(True)
            self.stim_stop_btn.setEnabled(True)
            self.stim_status.setText("刺激器已连接")
            self.stim_status.setStyleSheet("color: green")
            self.log_status("刺激器连接成功")
        else:
            self.stim_connect_btn.setEnabled(True)
            self.stim_disconnect_btn.setEnabled(False)
            self.ch1_on_btn.setEnabled(False)
            self.ch1_off_btn.setEnabled(False)
            self.ch2_on_btn.setEnabled(False)
            self.ch2_off_btn.setEnabled(False)
            self.stim_stop_btn.setEnabled(False)
            self.stim_status.setText("刺激器未连接")
            self.stim_status.setStyleSheet("color: red")
            self.log_status("刺激器已断开")
    
    def on_connect_clicked(self):
        """连接串口"""
        port = self.serial_combo.currentText()
        baudrate = int(self.baudrate_combo.currentText())
        self.connect_serial.emit(port, baudrate)
    
    def on_disconnect_clicked(self):
        """断开串口"""
        self.disconnect_serial.emit()
    
    def on_browse_clicked(self):
        """浏览保存目录"""
        directory = QFileDialog.getExistingDirectory(self, "选择保存目录")
        if directory:
            self.save_dir_edit.setText(directory)
    
    def on_start_clicked(self):
        """开始采集"""
        config = {
            'save_dir': self.save_dir_edit.text()
        }
        self.start_acquisition.emit(config)
    
    def on_stop_clicked(self):
        """停止采集"""
        self.stop_acquisition.emit()
    
    def on_save_clicked(self):
        """保存数据"""
        save_dir = self.save_dir_edit.text()
        self.save_data.emit(save_dir)
    
    def update_status(self):
        """更新状态信息"""
        # 这里可以添加实时状态更新逻辑
        pass
    
    def log_data(self, data):
        """记录数据到显示区域 - 线程安全"""
        self.update_data_log.emit(str(data))
    
    def _log_data_slot(self, data):
        """记录数据到显示区域的槽函数"""
        self.data_display.append(data)
        self.data_display.ensureCursorVisible()
    
    def log_status(self, message):
        """记录状态信息 - 线程安全"""
        self.update_status_log.emit(message)
    
    def _log_status_slot(self, message):
        """记录状态信息的槽函数"""
        self.status_text.append(f"[{QDateTime.currentDateTime().toString('HH:mm:ss')}] {message}")
        self.status_text.ensureCursorVisible()
    
    def update_connection_status(self, is_connected):
        """更新连接状态"""
        if is_connected:
            self.connect_btn.setEnabled(False)
            self.disconnect_btn.setEnabled(True)
            self.start_btn.setEnabled(True)
            self.log_status("串口连接成功")
        else:
            self.connect_btn.setEnabled(True)
            self.disconnect_btn.setEnabled(False)
            self.start_btn.setEnabled(False)
            self.stop_btn.setEnabled(False)
            self.save_btn.setEnabled(False)
            self.log_status("串口已断开")
    
    def update_acquisition_status(self, is_acquiring):
        """更新采集状态"""
        if is_acquiring:
            self.start_btn.setEnabled(False)
            self.stop_acq_btn.setEnabled(True)
            self.save_btn.setEnabled(False)
            self.log_status("开始数据采集")
        else:
            self.start_btn.setEnabled(True)
            self.stop_acq_btn.setEnabled(False)
            self.save_btn.setEnabled(True)
            self.log_status("停止数据采集")
    
    def on_edf_browse_clicked(self):
        """浏览EDF文件"""
        file_path, _ = QFileDialog.getOpenFileName(self, "选择EDF文件", "", "EDF Files (*.edf)")
        if file_path:
            self.edf_file_edit.setText(file_path)
    
    def on_load_edf_clicked(self):
        """加载EDF文件"""
        file_path = self.edf_file_edit.text()
        if file_path:
            self.load_edf_file.emit(file_path)
            self.log_status(f"加载EDF文件: {file_path}")
    
    def on_play_clicked(self):
        """播放EDF数据"""
        self.play_edf.emit()
        self.log_status("开始播放EDF数据")
        # 更新按钮状态
        self.play_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.stop_btn.setEnabled(True)
    
    def on_pause_clicked(self):
        """暂停EDF播放"""
        self.pause_edf.emit()
        self.log_status("暂停EDF数据播放")
        # 更新按钮状态
        self.play_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
    
    def on_stop_edf_clicked(self):
        """停止EDF播放"""
        self.stop_edf.emit()
        self.log_status("停止EDF数据播放")
        # 更新按钮状态
        self.play_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.stop_btn.setEnabled(False)
    
    def update_edf_controls(self, is_loaded):
        """更新EDF控制按钮状态"""
        self.play_btn.setEnabled(is_loaded)
        self.stop_btn.setEnabled(is_loaded)
    
    def update_edf_progress(self, progress):
        """更新EDF播放进度"""
        self.edf_progress.setValue(progress)
    
    def update_progress(self, progress):
        """更新进度条"""
        self.progress_bar.setValue(progress)
    
    def add_raw_data(self, raw_value):
        """添加原始波形数据到缓冲区 - 线程安全"""
        self.update_raw_wave.emit(raw_value)
    
    def _add_raw_data_slot(self, raw_value):
        """添加原始波形数据到缓冲区的槽函数"""
        # 移动缓冲区数据
        self.raw_wave_buffer = np.roll(self.raw_wave_buffer, -1)
        # 添加新数据到缓冲区末尾
        self.raw_wave_buffer[-1] = raw_value
    
    def add_signal_quality(self, quality):
        """添加信号质量数据到缓冲区 - 线程安全"""
        self.update_signal_quality.emit(quality)
    
    def _add_signal_quality_slot(self, quality):
        """添加信号质量数据到缓冲区的槽函数"""
        # 移动缓冲区数据
        self.signal_quality_buffer = np.roll(self.signal_quality_buffer, -1)
        # 添加新数据到缓冲区末尾
        self.signal_quality_buffer[-1] = quality
        # 更新信号质量显示
        self.signal_quality_label.setText(f"信号质量: {quality}/255")
    
    def apply_smoothing(self, data, window_size=5):
        """对数据应用平滑处理"""
        if len(data) < window_size:
            return data
        # 使用移动平均平滑
        window = np.ones(window_size) / window_size
        return np.convolve(data, window, mode='same')
    
    def update_plots(self):
        """更新所有绘图，包括平滑处理和数值显示"""
        # 计算时间轴
        time_array = np.linspace(-self.buffer_size/self.sample_rate, 0, self.buffer_size)
        
        # 应用平滑处理并更新原始波形曲线
        smoothed_raw = self.apply_smoothing(self.raw_wave_buffer)
        self.raw_wave_curve.setData(time_array, smoothed_raw)
        
        # 动态调整Y轴范围，确保所有数据都能显示
        if len(smoothed_raw) > 0:
            min_val = np.min(smoothed_raw)
            max_val = np.max(smoothed_raw)
            # 添加10%的边距，使数据看起来更美观
            margin = (max_val - min_val) * 0.1
            self.raw_plot_widget.setYRange(min_val - margin, max_val + margin)
        
        # 仅在update_bars方法中更新频带功率值，避免重复计算
        # 移除信号质量标签位置的重复设置
        # 移除不必要的阈值线重复绘制
        # 这些优化减少了每次更新的计算和渲染开销
    
    def update_bars(self):
        """更新频带功率柱状图"""
        # 首先更新频带功率值
        for band in self.frequency_bands.keys():
            # 计算最近100个点的均方根作为功率值
            recent_data = self.band_buffers[band][-100:]
            if len(recent_data) > 0:
                # 使用均方根作为功率指标
                rms_value = np.sqrt(np.mean(np.square(recent_data)))
                self.band_power_values[band] = rms_value
        
        # 然后更新柱状图
        for i, band in enumerate(self.band_names):
            # 获取当前频带功率值
            power_value = self.band_power_values[band]
            
            # 更新柱状图高度
            self.band_bars[i].setOpts(
                height=[power_value],
                x=[self.band_positions[i]]
            )
            
            # 更新数值标签
            self.band_bar_labels[i].setText(f"{power_value:.2f}")
            self.band_bar_labels[i].setPos(
                self.band_positions[i], 
                power_value + 10  # 标签位于柱子顶部上方
            )
        
        # 动态调整Y轴范围，确保所有柱子都可见
        max_power = max(self.band_power_values.values())
        if max_power > 0:
            self.band_bar_widget.setYRange(0, max_power * 1.2)  # 留20%的顶部空间
    
    # 频带数据更新方法
    def add_band_data(self, band, value):
        """添加频带数据到缓冲区 - 线程安全"""
        if band in self.frequency_bands:
            getattr(self, f'update_{band}').emit(value)
    
    # 频带数据槽函数
    def _add_delta_slot(self, value):
        """添加delta频带数据"""
        self.band_buffers['delta'] = np.roll(self.band_buffers['delta'], -1)
        self.band_buffers['delta'][-1] = value
    
    def _add_theta_slot(self, value):
        """添加theta频带数据"""
        self.band_buffers['theta'] = np.roll(self.band_buffers['theta'], -1)
        self.band_buffers['theta'][-1] = value
    
    def _add_alpha_slot(self, value):
        """添加alpha频带数据"""
        self.band_buffers['alpha'] = np.roll(self.band_buffers['alpha'], -1)
        self.band_buffers['alpha'][-1] = value
    
    def _add_beta_slot(self, value):
        """添加beta频带数据"""
        self.band_buffers['beta'] = np.roll(self.band_buffers['beta'], -1)
        self.band_buffers['beta'][-1] = value
    
    def _add_gamma_slot(self, value):
        """添加gamma频带数据"""
        self.band_buffers['gamma'] = np.roll(self.band_buffers['gamma'], -1)
        self.band_buffers['gamma'][-1] = value
    
    def show_error(self, message):
        """显示错误信息"""
        from PyQt5.QtWidgets import QMessageBox
        QMessageBox.critical(self, "错误", message)
    
    def show_info(self, message):
        """显示提示信息"""
        from PyQt5.QtWidgets import QMessageBox
        QMessageBox.information(self, "信息", message)

# 主函数，用于测试GUI
if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = EEGGUI()
    window.show()
    sys.exit(app.exec_())