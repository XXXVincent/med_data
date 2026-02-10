import sys
import os
import pyqtgraph as pg
import numpy as np
from scipy import signal
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QLabel, QPushButton, QComboBox, QLineEdit, QFileDialog, 
    QGroupBox, QGridLayout, QTextEdit, QSpinBox, QCheckBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QSplitter, QDoubleSpinBox
)
from PyQt5.QtCore import Qt, QDateTime, QTimer, pyqtSignal, QTime
from PyQt5.QtGui import QFont, QColor

class EEGGUI(QMainWindow):
    # 定义信号
    start_acquisition = pyqtSignal(dict)
    stop_acquisition = pyqtSignal()
    save_data = pyqtSignal(str)
    connect_serial = pyqtSignal(str, int)
    disconnect_serial = pyqtSignal()
    
    # SNR 相关信号
    start_snr_test = pyqtSignal() 
    update_snr_display_signal = pyqtSignal(float, bool, str) 
    update_loss_display_signal = pyqtSignal(float, float) 
    update_background_color_signal = pyqtSignal(str) 
    
    # [新增] 信号质量大提示信号 (State: "GOOD"/"BAD", Color: "green"/"red")
    update_quality_indicator_signal = pyqtSignal(str, str)

    # 电刺激相关信号
    connect_stimulator = pyqtSignal(str)
    disconnect_stimulator = pyqtSignal()
    # [修改] 单通道信号 + 频率
    stim_on = pyqtSignal()
    stim_off = pyqtSignal()
    stim_update_params = pyqtSignal(int, int) # intensity, frequency
    stop_all_stimulation = pyqtSignal()
    
    # 开环控制相关信号
    open_loop_control_toggled = pyqtSignal(bool)
    threshold_value_changed = pyqtSignal(int)
    
    # [新增] 滤波参数信号
    filter_params_changed = pyqtSignal(float, float, bool) # low, high, notch_enabled

    # 用于线程安全的GUI更新
    update_data_log = pyqtSignal(str)
    update_status_log = pyqtSignal(str)
    update_raw_wave = pyqtSignal(float) # 修改为 float 以支持滤波后的小数
    update_signal_quality = pyqtSignal(int)
    
    # 频带信号
    update_delta = pyqtSignal(float)
    update_theta = pyqtSignal(float)
    update_alpha = pyqtSignal(float)
    update_beta = pyqtSignal(float)
    update_gamma = pyqtSignal(float)
    
    def __init__(self):
        super().__init__()
        self.setWindowTitle("EEG脑电信号采集系统 (EEG Signal Acquisition System)")
        self.setGeometry(100, 100, 1400, 1200) 
        
        # 采样率设置为 250Hz
        self.sample_rate = 250  
        
        # 缓冲区大小增大到30秒
        self.max_history_sec = 30
        self.buffer_size = self.sample_rate * self.max_history_sec  
        
        # [新增] 总样本计数器，用于计算绝对时间
        self.total_sample_count = 0
        
        # [新增] 运行时间计时器
        self.elapsed_timer = QTimer()
        self.elapsed_timer.timeout.connect(self.update_run_time)
        self.run_start_time = None
        self.is_running = False
        
        # [修改] 自动缩放状态
        self.is_auto_scaling = False
        self.is_auto_updating_plot = False
        
        # 原始波形和信号质量缓冲区
        self.raw_wave_buffer = np.zeros(self.buffer_size)
        self.signal_quality_buffer = np.zeros(self.buffer_size)
        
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
        
        # 初始化各频带数据缓冲区
        self.band_buffers = {}
        for band in self.frequency_bands.keys():
            self.band_buffers[band] = np.zeros(self.buffer_size)
        
        # 柱状图相关初始化
        self.band_power_values = {band: 0.0 for band in self.frequency_bands.keys()}
        self.band_colors = {
            'delta': (139, 69, 19),  # 棕色
            'theta': (0, 128, 0),     # 深绿色
            'alpha': (0, 0, 255),     # 蓝色
            'mu1': (0, 128, 128),     # 青色
            'mu2': (128, 128, 0),     # 橄榄色
            'low_beta': (128, 0, 128),    # 紫色
            'high_beta': (255, 165, 0),    # 橙色
            'low_gamma': (255, 0, 0),      # 红色
            'high_gamma': (128, 128, 128)  # 灰色
        }
        
        # 初始化UI
        self.setup_ui()
        self.setup_plots()
        
        # 连接信号槽
        self.update_data_log.connect(self._log_data_slot)
        self.update_status_log.connect(self._log_status_slot)
        self.update_raw_wave.connect(self._add_raw_data_slot)
        self.update_signal_quality.connect(self._add_signal_quality_slot)
        
        self.update_snr_display_signal.connect(self._update_snr_display_slot)
        self.update_loss_display_signal.connect(self._update_loss_display_slot) 
        self.update_background_color_signal.connect(self._set_background_color_slot)
        self.update_quality_indicator_signal.connect(self._update_quality_indicator_slot)
        
        self.update_delta.connect(self._add_delta_slot)
        self.update_theta.connect(self._add_theta_slot)
        self.update_alpha.connect(self._add_alpha_slot)
        self.update_beta.connect(self._add_beta_slot)
        self.update_gamma.connect(self._add_gamma_slot)
        
        self.update_serial_ports()
        self.setup_timer()
    
    def setup_timer(self):
        """设置定时器"""
        # 绘图更新 (10Hz)
        self.plot_update_timer = QTimer()
        self.plot_update_timer.timeout.connect(self.update_plots)
        self.plot_update_timer.start(100)
        
        # [修改] 柱状图更新 (改为 1000ms / 1Hz)
        self.bar_update_timer = QTimer()
        self.bar_update_timer.timeout.connect(self.update_bars)
        self.bar_update_timer.start(1000)
    
    def setup_ui(self):
        """设置界面布局"""
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 使用 QHBoxLayout 将主界面分为 左侧(主要内容) 和 右侧(Event模块)
        main_h_layout = QHBoxLayout(central_widget)
        
        # --- 左侧内容容器 ---
        left_container = QWidget()
        left_layout = QVBoxLayout(left_container)
        left_layout.setContentsMargins(0, 0, 0, 0)
        
        # 1. 采集配置区域
        config_group = QGroupBox("采集配置 (Acquisition Config)")
        config_layout = QHBoxLayout() 
        
        config_layout.addWidget(QLabel("串口 (Port):"))
        self.serial_combo = QComboBox()
        self.serial_combo.setMinimumWidth(80)
        config_layout.addWidget(self.serial_combo)
        
        self.refresh_serial_btn = QPushButton("刷新 (Refresh)")
        config_layout.addWidget(self.refresh_serial_btn)
        self.refresh_serial_btn.clicked.connect(self.update_serial_ports)
        
        config_layout.addWidget(QLabel("波特率 (Baud):"))
        self.baudrate_combo = QComboBox()
        self.baudrate_combo.addItems(["9600", "19200", "38400", "57600", "115200"])
        self.baudrate_combo.setCurrentText("115200")
        self.baudrate_combo.setMinimumWidth(80)
        config_layout.addWidget(self.baudrate_combo)
        
        self.connect_btn = QPushButton("连接 (Connect)")
        self.connect_btn.clicked.connect(self.on_connect_clicked)
        config_layout.addWidget(self.connect_btn)
        
        self.disconnect_btn = QPushButton("断开 (Disconnect)")
        self.disconnect_btn.clicked.connect(self.on_disconnect_clicked)
        self.disconnect_btn.setEnabled(False)
        config_layout.addWidget(self.disconnect_btn)

        config_layout.addWidget(QLabel("保存目录 (Save Dir):"))
        self.save_dir_edit = QLineEdit()
        self.save_dir_edit.setText(os.path.join(os.getcwd(), "data"))
        config_layout.addWidget(self.save_dir_edit)
        
        self.browse_btn = QPushButton("浏览 (Browse)")
        self.browse_btn.clicked.connect(self.on_browse_clicked)
        config_layout.addWidget(self.browse_btn)
        
        config_group.setLayout(config_layout)
        left_layout.addWidget(config_group)
        
        # [新增] 信号处理配置区域 (滤波)
        filter_group = QGroupBox("信号处理 (Signal Processing)")
        filter_layout = QHBoxLayout()
        
        filter_layout.addWidget(QLabel("带通滤波 (Bandpass):"))
        
        self.bp_low_spin = QDoubleSpinBox()
        self.bp_low_spin.setRange(0.1, 10.0)
        self.bp_low_spin.setSingleStep(0.1)
        self.bp_low_spin.setValue(0.1)
        self.bp_low_spin.setSuffix(" Hz")
        self.bp_low_spin.valueChanged.connect(self.on_filter_params_changed)
        filter_layout.addWidget(self.bp_low_spin)
        
        filter_layout.addWidget(QLabel("~"))
        
        self.bp_high_spin = QDoubleSpinBox()
        self.bp_high_spin.setRange(1.0, 100.0)
        self.bp_high_spin.setSingleStep(1.0)
        self.bp_high_spin.setValue(30.0)
        self.bp_high_spin.setSuffix(" Hz")
        self.bp_high_spin.valueChanged.connect(self.on_filter_params_changed)
        filter_layout.addWidget(self.bp_high_spin)
        
        filter_layout.addSpacing(20)
        
        self.notch_check = QCheckBox("50Hz 陷波 (Notch)")
        self.notch_check.setChecked(True)
        self.notch_check.toggled.connect(self.on_filter_params_changed)
        filter_layout.addWidget(self.notch_check)
        
        filter_layout.addStretch()

        # 2. 控制按钮区域
        control_layout = QHBoxLayout()
        
        self.start_btn = QPushButton("开始采集 (Start)")
        self.start_btn.clicked.connect(self.on_start_clicked)
        self.start_btn.setEnabled(False)
        control_layout.addWidget(self.start_btn)
        
        self.stop_acq_btn = QPushButton("停止采集 (Stop)")
        self.stop_acq_btn.clicked.connect(self.on_stop_clicked)
        self.stop_acq_btn.setEnabled(False)
        control_layout.addWidget(self.stop_acq_btn)
        
        self.save_btn = QPushButton("保存数据 (Save)")
        self.save_btn.clicked.connect(self.on_save_clicked)
        self.save_btn.setEnabled(False)
        control_layout.addWidget(self.save_btn)
        
        self.snr_btn = QPushButton("SNR Test (校准/Calibration)")
        self.snr_btn.clicked.connect(self.on_snr_test_clicked)
        control_layout.addWidget(self.snr_btn)
        
        left_layout.addLayout(control_layout)
        
        # 3. 数据显示区域
        data_group = QGroupBox("数据显示 (Data Display)")
        data_layout = QVBoxLayout()
        
        # 视图控制和滤波设置区域
        view_control_layout = QHBoxLayout()
        
        # 数据显示设置
        view_control_layout.addWidget(QLabel("X轴窗口 (X-Window s):"))
        self.x_range_spin = QSpinBox()
        self.x_range_spin.setRange(2, 30)
        self.x_range_spin.setValue(10) # 默认10秒
        view_control_layout.addWidget(self.x_range_spin)
        
        view_control_layout.addWidget(QLabel("Y轴范围 (Y-Range ±μV):"))
        self.y_range_spin = QSpinBox()
        self.y_range_spin.setRange(10, 10000)
        self.y_range_spin.setValue(2000) # 默认2000
        self.y_range_spin.setSingleStep(50)
        self.y_range_spin.valueChanged.connect(self.on_y_range_changed)
        view_control_layout.addWidget(self.y_range_spin)
        
        # [修改] Auto Scale 按钮 (Toggle模式)
        self.auto_scale_btn = QPushButton("Auto: OFF")
        self.auto_scale_btn.setCheckable(True)
        self.auto_scale_btn.setFixedWidth(100)
        self.auto_scale_btn.clicked.connect(self.on_auto_scale_clicked)
        view_control_layout.addWidget(self.auto_scale_btn)
        
        view_control_layout.addSpacing(20)
        
        # 带通滤波参数设置
        view_control_layout.addWidget(QLabel("带通滤波 (Bandpass):"))
        
        self.bp_low_spin = QDoubleSpinBox()
        self.bp_low_spin.setRange(0.1, 100.0)
        self.bp_low_spin.setSingleStep(0.1)
        self.bp_low_spin.setValue(0.1)
        self.bp_low_spin.setSuffix(" Hz")
        self.bp_low_spin.valueChanged.connect(self.on_filter_params_changed)
        view_control_layout.addWidget(self.bp_low_spin)
        view_control_layout.addWidget(QLabel("(0.1-10.0 Hz)"))
        
        view_control_layout.addWidget(QLabel("~"))
        
        self.bp_high_spin = QDoubleSpinBox()
        self.bp_high_spin.setRange(0.1, 100.0)
        self.bp_high_spin.setSingleStep(1.0)
        self.bp_high_spin.setValue(30.0)
        self.bp_high_spin.setSuffix(" Hz")
        self.bp_high_spin.valueChanged.connect(self.on_filter_params_changed)
        view_control_layout.addWidget(self.bp_high_spin)
        view_control_layout.addWidget(QLabel("(1.0-100.0 Hz)"))
        
        view_control_layout.addSpacing(10)
        
        self.notch_check = QCheckBox("50Hz 陷波 (Notch)")
        self.notch_check.setChecked(True)
        self.notch_check.toggled.connect(self.on_filter_params_changed)
        view_control_layout.addWidget(self.notch_check)
        
        view_control_layout.addStretch()
        data_layout.addLayout(view_control_layout)
        
        self.plot_widget = None
        self.plot_layout = QVBoxLayout()
        data_layout.addLayout(self.plot_layout)
        
        data_group.setLayout(data_layout)
        left_layout.addWidget(data_group, stretch=1)
        
        # 将左侧容器加入主布局
        main_h_layout.addWidget(left_container, stretch=4)
        
        # --- 右侧模块 ---
        right_container = QWidget()
        right_container.setFixedWidth(300) # 稍微加宽以容纳电刺激设置
        right_layout = QVBoxLayout(right_container)
        
        # --- 事件标记模块 ---
        event_group = QGroupBox("事件标记 (Event Marker)")
        event_layout = QVBoxLayout(event_group)
        
        # Event 按钮
        self.event_buttons = [
            ("睁眼 (Eyes Open)", "EO"),
            ("闭眼 (Eyes Closed)", "EC"),
            ("开始任务 (Start Task)", "Start"),
            ("结束任务 (End Task)", "End"),
            ("伪影 (Artifact)", "Art")
        ]
        
        for name, code in self.event_buttons:
            btn = QPushButton(name)
            # 使用 lambda 捕获变量
            btn.clicked.connect(lambda checked, n=name: self.on_event_clicked(n))
            event_layout.addWidget(btn)
            
        # 自定义 Event 输入
        custom_event_layout = QHBoxLayout()
        self.custom_event_edit = QLineEdit()
        self.custom_event_edit.setPlaceholderText("自定义事件 (Custom Event)")
        custom_event_layout.addWidget(self.custom_event_edit)
        add_custom_btn = QPushButton("添加 (Add)")
        add_custom_btn.clicked.connect(lambda: self.on_event_clicked(self.custom_event_edit.text()))
        custom_event_layout.addWidget(add_custom_btn)
        event_layout.addLayout(custom_event_layout)
        
        event_layout.addSpacing(20)
        event_layout.addWidget(QLabel("事件日志 (Event Log):"))
        
        # Event 列表
        self.event_table = QTableWidget()
        self.event_table.setColumnCount(2)
        self.event_table.setHorizontalHeaderLabels(["时间 (Time)", "事件 (Event)"])
        self.event_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.event_table.verticalHeader().setVisible(False)
        event_layout.addWidget(self.event_table)
        
        event_group.setLayout(event_layout)
        right_layout.addWidget(event_group)
        
        # --- 电刺激控制模块 ---
        stimulation_group = QGroupBox("电刺激控制 (Stimulation Control)")
        stimulation_layout = QGridLayout()
        
        stimulation_layout.addWidget(QLabel("刺激端口 (Stim Port):"), 0, 0)
        self.stim_port_combo = QComboBox()
        stimulation_layout.addWidget(self.stim_port_combo, 0, 1)
        
        self.stim_connect_btn = QPushButton("连接刺激器 (Connect)")
        self.stim_connect_btn.clicked.connect(self.on_stim_connect_clicked)
        stimulation_layout.addWidget(self.stim_connect_btn, 1, 0)
        
        self.stim_disconnect_btn = QPushButton("断开刺激器 (Disconnect)")
        self.stim_disconnect_btn.clicked.connect(self.on_stim_disconnect_clicked)
        self.stim_disconnect_btn.setEnabled(False)
        stimulation_layout.addWidget(self.stim_disconnect_btn, 1, 1)
        
        self.stim_status = QLabel("未连接 (Disconnected)")
        self.stim_status.setStyleSheet("color: red")
        stimulation_layout.addWidget(self.stim_status, 2, 0, 1, 2)
        
        # 单通道设置
        stimulation_layout.addWidget(QLabel("强度 (Intensity 0-255):"), 3, 0)
        self.stim_intensity_spin = QSpinBox()
        self.stim_intensity_spin.setRange(0, 255)
        self.stim_intensity_spin.setValue(20)
        self.stim_intensity_spin.valueChanged.connect(self.on_stim_params_changed)
        stimulation_layout.addWidget(self.stim_intensity_spin, 3, 1)

        # [新增] 频率设置
        stimulation_layout.addWidget(QLabel("频率 (Freq Hz):"), 4, 0)
        self.stim_freq_spin = QSpinBox()
        self.stim_freq_spin.setRange(1, 100)
        self.stim_freq_spin.setValue(20)
        self.stim_freq_spin.valueChanged.connect(self.on_stim_params_changed)
        stimulation_layout.addWidget(self.stim_freq_spin, 4, 1)
        
        self.stim_on_btn = QPushButton("开启刺激 (Stim ON)")
        self.stim_on_btn.clicked.connect(self.on_stim_on_clicked)
        self.stim_on_btn.setEnabled(False)
        stimulation_layout.addWidget(self.stim_on_btn, 5, 0)
        
        self.stim_off_btn = QPushButton("关闭刺激 (Stim OFF)")
        self.stim_off_btn.clicked.connect(self.on_stim_off_clicked)
        self.stim_off_btn.setEnabled(False)
        stimulation_layout.addWidget(self.stim_off_btn, 5, 1)
        
        self.stim_stop_btn = QPushButton("紧急停止 (Emergency Stop)")
        self.stim_stop_btn.clicked.connect(self.on_stim_stop_clicked)
        self.stim_stop_btn.setEnabled(False)
        stimulation_layout.addWidget(self.stim_stop_btn, 6, 0, 1, 2)
        
        open_loop_group = QGroupBox("开环控制 (Open-Loop Control)")
        open_loop_layout = QGridLayout()
        
        self.open_loop_checkbox = QCheckBox("启用开环控制 (Enable Open-Loop)")
        self.open_loop_checkbox.clicked.connect(self.on_open_loop_toggled)
        open_loop_layout.addWidget(self.open_loop_checkbox, 0, 0, 1, 2)
        
        open_loop_layout.addWidget(QLabel("EEG信号阈值 (Threshold):"), 1, 0)
        self.threshold_spin = QSpinBox()
        self.threshold_spin.setRange(0, 2000)
        self.threshold_spin.setValue(500)
        self.threshold_spin.valueChanged.connect(self.on_threshold_changed)
        open_loop_layout.addWidget(self.threshold_spin, 1, 1)
        
        open_loop_group.setLayout(open_loop_layout)
        stimulation_layout.addWidget(open_loop_group, 7, 0, 1, 2)
        
        stimulation_group.setLayout(stimulation_layout)
        right_layout.addWidget(stimulation_group)
        
        main_h_layout.addWidget(right_container, stretch=1)
        
    def setup_plots(self):
        """设置绘图组件"""
        
        # 顶部状态栏
        self.plot_header_widget = QWidget()
        self.plot_header_layout = QHBoxLayout(self.plot_header_widget)
        self.plot_header_layout.setContentsMargins(5, 0, 5, 0)
        
        # [新增] 运行时间标签
        self.run_time_label = QLabel("时间 (Time): 00:00:00")
        self.run_time_label.setStyleSheet("font-weight: bold; font-size: 16px; color: #333;")
        self.plot_header_layout.addWidget(self.run_time_label)
        
        self.plot_header_layout.addSpacing(20)
        
        # 信号质量标签
        self.quality_label_large = QLabel("信号质量 (Quality): N/A")
        self.quality_label_large.setStyleSheet("font-weight: bold; font-size: 16px; color: #333;")
        self.plot_header_layout.addWidget(self.quality_label_large)

        self.plot_header_layout.addSpacing(20)

        # SNR 标签
        self.snr_label_fixed = QLabel("SNR: N/A")
        self.snr_label_fixed.setStyleSheet("font-weight: bold; font-size: 14px; color: black;")
        self.plot_header_layout.addWidget(self.snr_label_fixed)
        
        self.plot_header_layout.addSpacing(10)
        
        # 丢包率标签
        self.loss_label_fixed = QLabel("Loss: 0.0%")
        self.loss_label_fixed.setStyleSheet("font-weight: bold; font-size: 14px; color: blue;")
        self.plot_header_layout.addWidget(self.loss_label_fixed)
        
        self.plot_header_layout.addStretch()
        
        self.plot_layout.addWidget(self.plot_header_widget)
        
        # 原始波形绘图
        # [修改] 自定义 PlotWidget 以处理滚轮事件
        class WheelPlotWidget(pg.PlotWidget):
            def __init__(self, parent_gui, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.parent_gui = parent_gui

            def wheelEvent(self, event):
                # 检查是否按下了 Ctrl 键，如果按下则执行默认缩放（X轴）
                modifiers = QApplication.keyboardModifiers()
                if modifiers == Qt.ControlModifier:
                    super().wheelEvent(event)
                    return

                # 否则，滚轮调整 Y 轴范围
                delta = event.angleDelta().y()
                current_val = self.parent_gui.y_range_spin.value()
                
                # 如果开启了自动缩放，手动滚轮会临时关闭它
                if self.parent_gui.is_auto_scaling:
                    self.parent_gui.auto_scale_btn.setChecked(False)
                    self.parent_gui.on_auto_scale_clicked()

                step = 100
                if delta > 0:
                    new_val = max(50, current_val - step)
                else:
                    new_val = min(10000, current_val + step)
                
                self.parent_gui.y_range_spin.setValue(new_val)

        self.raw_plot_widget = WheelPlotWidget(self)
        self.plot_layout.addWidget(self.raw_plot_widget)
        
        self.raw_plot_widget.setTitle("EEG原始波形 (EEG Raw Waveform) - 滚轮缩放Y轴 (Wheel to Scale Y)")
        self.raw_plot_widget.setLabel('left', '幅值 (Amplitude μV)')
        self.raw_plot_widget.setLabel('bottom', '时间 (Time s)')
        # 初始范围设置
        self.raw_plot_widget.setYRange(-2000, 2000)
        self.raw_plot_widget.setXRange(0, 10) 
        self.raw_plot_widget.setBackground('w')
        self.raw_plot_widget.showGrid(x=True, y=True, alpha=0.3)
        
        # 允许鼠标在X轴上滚动/缩放
        self.raw_plot_widget.setMouseEnabled(x=True, y=False)
        
        # 连接范围改变信号，用于同步滚轮缩放和SpinBox
        self.raw_plot_widget.plotItem.sigRangeChanged.connect(self.on_plot_range_changed)
        
        self.raw_wave_curve = self.raw_plot_widget.plot(
            pen=pg.mkPen(color='b', width=2, style=Qt.SolidLine),
            name='原始波形'
        )
        
        # 频带功率柱状图
        self.band_bar_widget = pg.PlotWidget()
        self.plot_layout.addWidget(self.band_bar_widget)
        
        self.band_bar_widget.setTitle("EEG频带相对功率 (EEG Band Relative Power)")
        self.band_bar_widget.setLabel('left', '相对功率 (Relative Power %)')
        self.band_bar_widget.setLabel('bottom', '频带 (Frequency Band)')
        self.band_bar_widget.setYRange(0, 100)
        self.band_bar_widget.setBackground('w')
        self.band_bar_widget.showGrid(x=True, y=True, alpha=0.3)
        
        self.band_names = list(self.frequency_bands.keys())
        self.band_positions = np.arange(len(self.band_names))
        self.bar_width = 0.6
        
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
        
        self.band_bar_widget.setXRange(-0.5, len(self.band_names)-0.5)
        self.band_bar_widget.getAxis('bottom').setTicks([list(zip(self.band_positions, self.band_names))])
        
        self.band_bar_labels = []
        for i, band in enumerate(self.band_names):
            label = pg.TextItem(
                text="0.0%",
                anchor=(0.5, 1.0),
                color='black'
            )
            label.setFont(QFont("Arial", 10, QFont.Bold))
            self.band_bar_widget.addItem(label)
            self.band_bar_labels.append(label)
            label.setPos(self.band_positions[i], 0)
        
        # [新增] 频带功率随时间变化的线图
        self.band_power_time_widget = pg.PlotWidget()
        self.plot_layout.addWidget(self.band_power_time_widget)
        
        self.band_power_time_widget.setTitle("频带功率随时间变化 (Band Power Over Time)")
        self.band_power_time_widget.setLabel('left', '相对功率 (Relative Power %)')
        self.band_power_time_widget.setLabel('bottom', '时间 (Time s)')
        self.band_power_time_widget.setYRange(0, 100)
        self.band_power_time_widget.setXRange(0, 30) # 默认显示30秒
        self.band_power_time_widget.setBackground('w')
        self.band_power_time_widget.showGrid(x=True, y=True, alpha=0.3)
        
        # 添加图例
        self.band_power_time_widget.addLegend()
        
        # 初始化频带功率时间序列数据
        self.band_power_history = {}
        self.band_power_curves = {}
        self.time_history = []
        self.max_time_points = 300 # 30秒 * 10Hz
        
        # 为每个频带创建曲线
        for band in self.band_names:
            self.band_power_history[band] = []
            self.band_power_curves[band] = self.band_power_time_widget.plot(
                pen=pg.mkPen(color=self.band_colors[band], width=2),
                name=band
            )
        
    def update_serial_ports(self):
        from serial_comm import SerialCommunication
        serial_comm = SerialCommunication()
        ports = serial_comm.get_available_ports()
        
        self.serial_combo.clear()
        self.serial_combo.addItems(ports)
        self.log_status(f"可用串口: {ports}")
        
        self.stim_port_combo.clear()
        self.stim_port_combo.addItems(ports)
        
    # 信号发射函数
    def on_stim_connect_clicked(self): self.connect_stimulator.emit(self.stim_port_combo.currentText())
    def on_stim_disconnect_clicked(self): self.disconnect_stimulator.emit()
    def on_stim_on_clicked(self): self.stim_on.emit()
    def on_stim_off_clicked(self): self.stim_off.emit()
    def on_stim_stop_clicked(self): self.stop_all_stimulation.emit()
    def on_open_loop_toggled(self, checked): self.open_loop_control_toggled.emit(checked)
    def on_threshold_changed(self, value): self.threshold_value_changed.emit(value)
    
    def on_stim_params_changed(self):
        intensity = self.stim_intensity_spin.value()
        freq = self.stim_freq_spin.value()
        self.stim_update_params.emit(intensity, freq)

    def on_filter_params_changed(self):
        low = self.bp_low_spin.value()
        high = self.bp_high_spin.value()
        notch = self.notch_check.isChecked()
        self.filter_params_changed.emit(low, high, notch)

    # [修改] Auto Scale 处理 (Toggle)
    def on_auto_scale_clicked(self):
        """切换自动调整Y轴范围"""
        if self.auto_scale_btn.isChecked():
            self.is_auto_scaling = True
            self.auto_scale_btn.setText("Auto: ON")
            self.auto_scale_btn.setStyleSheet("background-color: #ccffcc;") # 浅绿色表示开启
        else:
            self.is_auto_scaling = False
            self.auto_scale_btn.setText("Auto: OFF")
            self.auto_scale_btn.setStyleSheet("")

    # 视图设置改变回调
    def on_y_range_changed(self):
        y_range = self.y_range_spin.value()
        self.raw_plot_widget.setYRange(-y_range, y_range)

    # 监听绘图区域变化（例如用户滚轮缩放X轴）
    def on_plot_range_changed(self, _, view_range):
        # 如果是定时器自动更新触发的，忽略
        if self.is_auto_updating_plot:
            return
            
        # 获取当前X轴范围
        x_range = view_range[0]
        width = x_range[1] - x_range[0]
        
        # 更新SpinBox的值，但不触发信号（避免递归）
        current_spin_val = self.x_range_spin.value()
        new_val = int(round(width))
        
        # 限制范围在SpinBox允许范围内
        if new_val < self.x_range_spin.minimum(): new_val = self.x_range_spin.minimum()
        if new_val > self.x_range_spin.maximum(): new_val = self.x_range_spin.maximum()
        
        if new_val != current_spin_val:
            self.x_range_spin.blockSignals(True)
            self.x_range_spin.setValue(new_val)
            self.x_range_spin.blockSignals(False)
    
    # [新增] Event 点击处理
    def on_event_clicked(self, event_name):
        if not event_name: return
        
        # 1. 获取当前时间 (秒)
        current_time_sec = self.total_sample_count / self.sample_rate
        
        # 2. 在图表上添加标记线
        line = pg.InfiniteLine(pos=current_time_sec, angle=90, pen=pg.mkPen('r', width=1, style=Qt.DashLine))
        label = pg.InfLineLabel(line, text=event_name, position=0.9, color=(255, 0, 0), movable=True)
        self.raw_plot_widget.addItem(line)
        
        # 3. 添加到表格
        row = self.event_table.rowCount()
        self.event_table.insertRow(row)
        self.event_table.setItem(row, 0, QTableWidgetItem(f"{current_time_sec:.2f}s"))
        self.event_table.setItem(row, 1, QTableWidgetItem(event_name))
        self.event_table.scrollToBottom()
        
        self.log_status(f"Event Added: {event_name} at {current_time_sec:.2f}s")

    def update_stimulation_status(self, is_connected):
        if is_connected:
            self.stim_connect_btn.setEnabled(False)
            self.stim_disconnect_btn.setEnabled(True)
            self.stim_on_btn.setEnabled(True)
            self.stim_off_btn.setEnabled(True)
            self.stim_stop_btn.setEnabled(True)
            self.stim_status.setText("已连接 (Connected)")
            self.stim_status.setStyleSheet("color: green")
            self.log_status("刺激器连接成功")
        else:
            self.stim_connect_btn.setEnabled(True)
            self.stim_disconnect_btn.setEnabled(False)
            self.stim_on_btn.setEnabled(False)
            self.stim_off_btn.setEnabled(False)
            self.stim_stop_btn.setEnabled(False)
            self.stim_status.setText("未连接 (Disconnected)")
            self.stim_status.setStyleSheet("color: red")
            self.log_status("刺激器已断开")
    
    def on_connect_clicked(self):
        # 连接时重置计数器
        self.total_sample_count = 0
        self.raw_wave_buffer = np.zeros(self.buffer_size) # 清空波形缓冲
        
        # 清空 Event 列表和图表上的线
        self.event_table.setRowCount(0)
        # 注意：这里需要清理旧的 InfiniteLine，简单起见可以 clear() 但会清除曲线，所以最好遍历 items 删除 InfiniteLine
        for item in self.raw_plot_widget.items():
            if isinstance(item, pg.InfiniteLine):
                self.raw_plot_widget.removeItem(item)

        # 立即重置视图到 0-10
        self.raw_plot_widget.setXRange(0, self.x_range_spin.value())
        
        port = self.serial_combo.currentText()
        baudrate = int(self.baudrate_combo.currentText())
        self.connect_serial.emit(port, baudrate)
    
    def on_disconnect_clicked(self): self.disconnect_serial.emit()
    
    def on_browse_clicked(self):
        directory = QFileDialog.getExistingDirectory(self, "选择保存目录 (Select Save Directory)")
        if directory: self.save_dir_edit.setText(directory)
    
    def on_start_clicked(self):
        config = {'save_dir': self.save_dir_edit.text()}
        self.start_acquisition.emit(config)
        
        # [新增] 开始计时
        self.run_start_time = QDateTime.currentDateTime()
        self.is_running = True
        self.elapsed_timer.start(1000) # 每秒更新一次
    
    def on_stop_clicked(self): 
        self.stop_acquisition.emit()
        # [新增] 停止计时
        self.is_running = False
        self.elapsed_timer.stop()
    
    def on_save_clicked(self): self.save_data.emit(self.save_dir_edit.text())
    
    # [新增] 更新运行时间显示
    def update_run_time(self):
        if self.is_running and self.run_start_time:
            now = QDateTime.currentDateTime()
            seconds = self.run_start_time.secsTo(now)
            
            # 格式化为 HH:mm:ss
            h = seconds // 3600
            m = (seconds % 3600) // 60
            s = seconds % 60
            self.run_time_label.setText(f"时间 (Time): {h:02}:{m:02}:{s:02}")

    def on_snr_test_clicked(self):
        self.start_snr_test.emit()
        self.log_status("请求开始 SNR 校准...")
    
    def update_snr_display(self, value, is_good, status_text):
        self.update_snr_display_signal.emit(value, is_good, status_text)
        
    def _update_snr_display_slot(self, value, is_good, status_text):
        """更新 SNR 显示"""
        text = f"信噪比 (SNR): {value:.2f} ({status_text})"
        
        if status_text == "Calibrating...":
            color_style = "color: black;"
        elif is_good:
            color_style = "color: green;"
        else:
            color_style = "color: red;"
            
        self.snr_label_fixed.setText(text)
        self.snr_label_fixed.setStyleSheet(f"font-weight: bold; font-size: 14px; {color_style}")

    def update_loss_display(self, loss, rate):
        self.update_loss_display_signal.emit(loss, rate)

    def _update_loss_display_slot(self, loss, rate):
        # 限制丢包率显示不超过250%
        display_loss = loss
        rate = min(rate, 250.0)
        text = f"丢包 (Loss): {display_loss:.1f}% | 帧率 (Rate): {rate:.1f}Hz"
        self.loss_label_fixed.setText(text)

    def _update_quality_indicator_slot(self, state, color):
        self.quality_label_large.setText(f"信号质量 (Quality): {state}")
        self.quality_label_large.setStyleSheet("font-weight: bold; font-size: 16px; color: #333;")

    def set_background_color(self, color_hex):
        self.update_background_color_signal.emit(color_hex)
        
    def _set_background_color_slot(self, color_hex):
        self.raw_plot_widget.setBackground(color_hex)

    def update_status(self): pass
    def log_data(self, data): self.update_data_log.emit(str(data))
    def _log_data_slot(self, data): pass 
    def log_status(self, message): self.update_status_log.emit(message)
    def _log_status_slot(self, message): print(f"[{QDateTime.currentDateTime().toString('HH:mm:ss')}] {message}")
    
    def update_connection_status(self, is_connected):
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
    
    def update_progress(self, progress): pass
    
    def add_raw_data(self, raw_value): self.update_raw_wave.emit(raw_value)
    def _add_raw_data_slot(self, raw_value):
        # 计数器增加
        self.total_sample_count += 1
        self.raw_wave_buffer = np.roll(self.raw_wave_buffer, -1)
        self.raw_wave_buffer[-1] = raw_value
    
    def add_signal_quality(self, quality): self.update_signal_quality.emit(quality)
    def _add_signal_quality_slot(self, quality):
        self.signal_quality_buffer = np.roll(self.signal_quality_buffer, -1)
        self.signal_quality_buffer[-1] = quality
    
    def apply_smoothing(self, data, window_size=5):
        if len(data) < window_size: return data
        window = np.ones(window_size) / window_size
        return np.convolve(data, window, mode='same')
    
    def update_plots(self):
        """更新波形图"""
        # 计算当前的绝对时间点 (秒)
        current_end_time = self.total_sample_count / self.sample_rate
        
        # 构建绝对时间轴：从 (当前时间 - 30s) 到 (当前时间)
        # 这样 Event Marker 可以固定在绝对时间点上，波形向左移动
        time_array = np.linspace(current_end_time - self.max_history_sec, current_end_time, self.buffer_size)
        smoothed_raw = self.apply_smoothing(self.raw_wave_buffer)
        
        self.raw_wave_curve.setData(time_array, smoothed_raw)
        
        # 获取用户在 SpinBox 中设置的窗口宽度
        window_width = self.x_range_spin.value()
        
        # 设置标志位，防止 setXRange 触发我们自己的 on_plot_range_changed 逻辑
        self.is_auto_updating_plot = True
        
        # 逻辑：
        # 如果当前时间小于窗口宽度（例如才采集了5秒，窗口是10秒），
        # 强制显示 0 到 10秒，这样波形会从左向右填充。
        if current_end_time < window_width:
            self.raw_plot_widget.setXRange(0, window_width, padding=0)
        else:
            # 否则，进入滚动模式
            self.raw_plot_widget.setXRange(current_end_time - window_width, current_end_time, padding=0)
        
        # [新增] 自动缩放逻辑
        if self.is_auto_scaling:
            # 获取当前显示窗口内的数据
            samples_to_check = int(window_width * self.sample_rate)
            if samples_to_check > len(self.raw_wave_buffer):
                data_segment = self.raw_wave_buffer
            else:
                data_segment = self.raw_wave_buffer[-samples_to_check:]
            
            if len(data_segment) > 0:
                max_val = np.max(np.abs(data_segment))
                target_range = int(max_val * 1.1)
                if target_range < 50: target_range = 50
                
                # 更新 SpinBox，这会自动触发 on_y_range_changed 更新图表
                self.y_range_spin.blockSignals(True)
                self.y_range_spin.setValue(target_range)
                self.y_range_spin.blockSignals(False)
                self.raw_plot_widget.setYRange(-target_range, target_range)

        self.is_auto_updating_plot = False
    
    def update_bars(self):
        """更新频带功率柱状图"""
        # [修改] 频带能量更新优化
        # 关键修正：使用更长的数据窗口 (例如20秒) 来模拟 tgam_parserxj 的稳定性
        # tgam_parserxj 使用了20秒的历史数据进行 Welch 平均
        
        long_window_samples = int(20 * self.sample_rate) # 5000 samples
        
        # 检查缓冲区是否有足够的数据
        if self.raw_wave_buffer[-1] == 0 and self.raw_wave_buffer[-10] == 0:
            return

        # 取最近20秒的数据（如果不足20秒则取全部）
        if self.total_sample_count < long_window_samples:
             data = self.raw_wave_buffer[-self.total_sample_count:]
        else:
             data = self.raw_wave_buffer[-long_window_samples:]
             
        sf = self.sample_rate
        
        try:
            # nperseg 保持 2秒 (500点)，这样 Welch 算法会将 20秒的数据切分成
            # 多个 2秒的片段并取平均，从而获得非常稳定的频谱估计
            nperseg = int(2 * sf) 
            
            if len(data) < nperseg: 
                return

            f, Pxx = signal.welch(data, sf, nperseg=nperseg)
            
            idx_total = np.logical_and(f >= 0.5, f <= 100)
            total_power = np.sum(Pxx[idx_total])
            
            if total_power > 0:
                for i, band_name in enumerate(self.band_names):
                    low, high = self.frequency_bands[band_name]
                    
                    if high == 100:
                        idx_band = np.logical_and(f >= low, f <= high)
                    else:
                        idx_band = np.logical_and(f >= low, f < high)
                        
                    band_power = np.sum(Pxx[idx_band])
                    relative_power = (band_power / total_power) * 100
                    self.band_power_values[band_name] = relative_power
                    
                    self.band_bars[i].setOpts(
                        height=[relative_power],
                        x=[self.band_positions[i]]
                    )
                    
                    self.band_bar_labels[i].setText(f"{relative_power:.1f}%")
                    self.band_bar_labels[i].setPos(
                        self.band_positions[i], 
                        relative_power + 2 
                    )
            
            self.band_bar_widget.setYRange(0, 100)
            
            # [新增] 更新频带功率随时间变化的线图
            current_time = self.total_sample_count / self.sample_rate
            
            # 更新时间历史
            self.time_history.append(current_time)
            
            # 更新各频带功率历史
            for band_name in self.band_names:
                self.band_power_history[band_name].append(self.band_power_values[band_name])
            
            # 保持历史数据在最大长度内
            if len(self.time_history) > self.max_time_points:
                self.time_history.pop(0)
                for band_name in self.band_names:
                    self.band_power_history[band_name].pop(0)
            
            # 更新各频带曲线
            for band_name in self.band_names:
                self.band_power_curves[band_name].setData(
                    self.time_history,
                    self.band_power_history[band_name]
                )
            
            # 自动调整X轴范围以显示最新数据
            if len(self.time_history) > 0:
                current_end_time = self.time_history[-1]
                display_duration = 30  # 默认显示30秒
                if current_end_time > display_duration:
                    self.band_power_time_widget.setXRange(
                        current_end_time - display_duration,
                        current_end_time
                    )
                else:
                    self.band_power_time_widget.setXRange(0, display_duration)
            
        except Exception as e:
            print(f"Error calculating band power: {e}")

    def add_band_data(self, band, value):
        if band in self.frequency_bands:
            getattr(self, f'update_{band}').emit(value)
    
    def _add_delta_slot(self, value): self.band_buffers['delta'] = np.roll(self.band_buffers['delta'], -1); self.band_buffers['delta'][-1] = value
    def _add_theta_slot(self, value): self.band_buffers['theta'] = np.roll(self.band_buffers['theta'], -1); self.band_buffers['theta'][-1] = value
    def _add_alpha_slot(self, value): self.band_buffers['alpha'] = np.roll(self.band_buffers['alpha'], -1); self.band_buffers['alpha'][-1] = value
    def _add_beta_slot(self, value): self.band_buffers['beta'] = np.roll(self.band_buffers['beta'], -1); self.band_buffers['beta'][-1] = value
    def _add_gamma_slot(self, value): self.band_buffers['gamma'] = np.roll(self.band_buffers['gamma'], -1); self.band_buffers['gamma'][-1] = value
    
    def show_error(self, message):
        from PyQt5.QtWidgets import QMessageBox
        QMessageBox.critical(self, "错误 (Error)", message)
    
    def show_info(self, message):
        from PyQt5.QtWidgets import QMessageBox
        QMessageBox.information(self, "信息 (Info)", message)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = EEGGUI()
    window.show()
    sys.exit(app.exec_())