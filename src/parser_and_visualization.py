import serial
import matplotlib.pyplot as plt
import matplotlib.animation as animation
import threading
import time
import numpy as np
import mne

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
        self.raw_data = []  # 用于实时绘图的数据（最近500个）
        self.all_raw_data = []  # 用于保存的所有原始数据
        self.start_time = None  # 开始时间戳
        self.end_time = None  # 结束时间戳
        self.sample_rate = 250  # 默认采样率，后续会根据实际数据计算
        self.packet_count = 0  # 串口数据包计数器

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
                return self.PST_PACKET_CHECKSUM_FAILED
            else:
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
                    rawWaveData = (self.payload[i] << 8) | (self.payload[i + 1] & 0xFF)
                    if rawWaveData > 32768:
                        rawWaveData -= 65536
                    # 记录开始时间
                    if self.start_time is None:
                        self.start_time = time.time()
                    # 添加到实时绘图数据
                    self.raw_data.append(rawWaveData)
                    if len(self.raw_data) > 500:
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

    def getRawWaveValue(self, highOrderByte, lowOrderByte):
        hi = int(highOrderByte)
        lo = int(lowOrderByte) & 0xFF
        value = (hi << 8) | lo
        return value

class TGAMReader:
    def __init__(self, port, baudrate=57600):
        self.port = port
        self.baudrate = baudrate
        self.ser = None
        self.parser = Parser()
        self.running = False
        self.thread = None
        # 性能监控变量
        self.start_time = time.time()
        self.total_packets = 0
        self.total_data_points = 0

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
                        self.parser.parseByte(byte)
                    # 清空已处理的缓冲区
                    buffer = bytearray()
            except Exception as e:
                print(f"Error reading data: {e}")
                time.sleep(0.001)

    def get_raw_data(self):
        return self.parser.raw_data

    def get_packet_count(self):
        return self.parser.packet_count

    def get_all_raw_data(self):
        return self.parser.all_raw_data

    def get_sample_rate(self):
        return self.parser.sample_rate

    def get_start_time(self):
        return self.parser.start_time

    def get_end_time(self):
        return self.parser.end_time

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

def animate(i, reader, ax, line):
    data = reader.get_raw_data()
    if data:
        line.set_data(range(len(data)), data)
        ax.set_xlim(0, len(data))
        ax.set_ylim(min(data) - 50, max(data) + 50)
    return line,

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
        # 转换单位为mV（假设原始数据已经是mV单位）
        # 如果原始数据是μV，则需要除以1000
        # data_array = data_array / 1000  # 从μV转换为mV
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

    # 设置绘图
    fig, ax = plt.subplots(figsize=(10, 6))
    line, = ax.plot([], [], '-r', lw=1)
    ax.set_title('TGAM Raw EEG Data')
    ax.set_xlabel('Samples')
    ax.set_ylabel('Raw Value')
    ax.grid(True)

    # 创建动画
    ani = animation.FuncAnimation(fig, animate, fargs=(reader, ax, line), 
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
        else:
            print("No data to save.")

if __name__ == "__main__":
    main()