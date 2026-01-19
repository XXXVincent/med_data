import sys
import os
import pyqtgraph as pg
import numpy as np
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QLabel, QPushButton, QComboBox, QLineEdit, QFileDialog, 
    QDateTimeEdit, QGroupBox, QGridLayout, QTextEdit, QProgressBar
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
        self.plot_update_timer.start(30)  # 提高更新频率到33Hz
        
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
        
        # 3. 控制按钮区域
        control_layout = QHBoxLayout()
        
        self.start_btn = QPushButton("开始采集")
        self.start_btn.clicked.connect(self.on_start_clicked)
        self.start_btn.setEnabled(False)
        control_layout.addWidget(self.start_btn)
        
        self.stop_btn = QPushButton("停止采集")
        self.stop_btn.clicked.connect(self.on_stop_clicked)
        self.stop_btn.setEnabled(False)
        control_layout.addWidget(self.stop_btn)
        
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
        
        # 5. 状态信息区域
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
        self.raw_plot_widget.setLabel('left', '幅值')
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
    
    def setup_timer(self):
        """设置定时器，用于更新界面元素"""
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_status)
        self.timer.start(1000)  # 每秒更新一次
    
    def update_serial_ports(self):
        """更新可用串口列表"""
        from serial_comm import SerialCommunication
        serial_comm = SerialCommunication()
        ports = serial_comm.get_available_ports()
        
        self.serial_combo.clear()
        self.serial_combo.addItems(ports)
        self.log_status(f"可用串口: {ports}")
    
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
            self.stop_btn.setEnabled(True)
            self.save_btn.setEnabled(False)
            self.log_status("开始数据采集")
        else:
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            self.save_btn.setEnabled(True)
            self.log_status("停止数据采集")
    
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
        
        # 更新频带功率值（用于柱状图）
        for band in self.frequency_bands.keys():
            # 计算最近100个点的均方根作为功率值
            recent_data = self.band_buffers[band][-100:]
            if len(recent_data) > 0:
                # 使用均方根作为功率指标
                rms_value = np.sqrt(np.mean(np.square(recent_data)))
                self.band_power_values[band] = rms_value
        
        # 更新信号质量指示器位置
        self.signal_quality_label.setPos(
            0, 
            self.raw_plot_widget.viewRange()[1][1]
        )
    
    def update_bars(self):
        """更新频带功率柱状图"""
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