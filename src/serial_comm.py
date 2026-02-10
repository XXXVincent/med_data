import serial
import threading
import time

class SerialCommunication:
    def __init__(self):
        self.ser = None
        self.is_connected = False
        self.is_reading = False
        self.data_callback = None
        self.disconnect_callback = None
        self.read_thread = None
        self.baudrate = 115200
        self.port = None
    
    def connect(self, port, baudrate=115200):
        """连接到指定串口"""
        try:
            self.ser = serial.Serial(
                port=port,
                baudrate=baudrate,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                bytesize=serial.EIGHTBITS,
                timeout=1
            )
            self.is_connected = True
            self.port = port
            self.baudrate = baudrate
            return True
        except Exception as e:
            print(f"串口连接失败: {e}")
            return False
    
    def disconnect(self):
        """断开串口连接"""
        if self.is_connected:
            self.stop_reading()
            if self.ser:
                self.ser.close()
                self.ser = None
            self.is_connected = False
            return True
        return False
    
    def start_reading(self, callback, disconnect_callback=None):
        """开始读取串口数据"""
        if not self.is_connected:
            return False
        
        self.is_reading = True
        self.data_callback = callback
        self.disconnect_callback = disconnect_callback
        self.read_thread = threading.Thread(target=self._read_loop)
        self.read_thread.daemon = True
        self.read_thread.start()
        return True
    
    def stop_reading(self):
        """停止读取串口数据"""
        self.is_reading = False
        if self.read_thread:
            self.read_thread.join(timeout=1)
        return True
    
    def _read_loop(self):
        """读取循环，在后台线程中运行"""
        while self.is_reading and self.is_connected:
            try:
                if self.ser.in_waiting > 0:
                    data = self.ser.read(self.ser.in_waiting)
                    if self.data_callback:
                        self.data_callback(data)
                time.sleep(0.001)  # 短暂休眠，减少CPU占用
            except Exception as e:
                print(f"读取串口数据失败: {e}")
                # 发生异常时，可能是设备断开连接
                # 检查串口是否仍然打开
                if self.ser and not self.ser.is_open:
                    print("设备已断开连接")
                    self.is_connected = False
                    # 通知回调设备断开
                    if hasattr(self, 'disconnect_callback') and self.disconnect_callback:
                        self.disconnect_callback()
                # 短暂休眠后继续，避免CPU占用过高
                time.sleep(0.1)
    
    def get_available_ports(self):
        """获取可用串口列表"""
        from serial.tools.list_ports import comports
        return [port.device for port in comports()]
    
    def send_command(self, command):
        """发送命令到串口"""
        if self.is_connected and self.ser:
            try:
                self.ser.write(command.encode())
                return True
            except Exception as e:
                print(f"发送命令失败: {e}")
                return False
        return False