#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
电刺激控制器模块
用于控制无锡市思知瑞科技有限公司的电刺激设备
通信协议基于提供的Arduino代码分析
"""

import serial
import time
import threading
import logging
from typing import Dict, List, Optional

# 设置日志记录
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class StimulationController:
    """
    电刺激控制器类，用于控制电刺激设备的各种参数
    
    属性:
        port: 串口端口名
        baudrate: 波特率，默认为115200
        timeout: 串口超时时间，默认为1秒
        ser: 串口对象
        is_connected: 是否已连接到设备
    """
    
    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 1.0, callback=None):
        """
        初始化电刺激控制器
        
        参数:
            port: 串口端口名
            baudrate: 波特率，默认为115200
            timeout: 串口超时时间，默认为1秒
            callback: 串口数据接收回调函数
        """
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.ser = None
        self.is_connected = False
        self.callback = callback
        
        # 初始化数据包，基于Arduino代码分析
        # 数据包格式: [0xFA, 0x01, 0x61, 0x94, 0x00, 0x14, 0x61, 0x94, 0x00, 0x14, ch1_state, ch2_state, ch1_intensity, ch2_intensity, 0xAF]
        self.packet = [
            0xFA, 0x01, 0x61, 0x94, 0x00, 0x14, 0x61, 0x94, 0x00, 0x14,
            0x00, 0x00, 0x14, 0x28, 0xAF  # 默认：关闭所有通道，通道1强度20，通道2强度40
        ]
        
        # 串口监听线程
        self.listen_thread = None
        self.listen_running = False
    
    def _listen_serial(self) -> None:
        """
        监听串口数据，持续读取设备返回的信息
        """
        logger.info("开始监听串口数据")
        while self.listen_running and self.ser and self.ser.is_open:
            try:
                if self.ser.in_waiting > 0:
                    # 读取所有可用数据
                    data = self.ser.read_all()
                    if data:
                        # 记录接收到的数据
                        logger.debug(f"接收到串口数据: {data}")
                        logger.debug(f"接收到串口数据（十六进制）: {[hex(b) for b in data]}")
                        
                        # 如果设置了回调函数，调用回调函数
                        if self.callback:
                            try:
                                self.callback(data)
                            except Exception as e:
                                logger.error(f"调用回调函数失败: {str(e)}")
                # 短暂睡眠，减少CPU占用
                time.sleep(0.1)
            except Exception as e:
                logger.error(f"监听串口数据失败: {str(e)}")
                # 短暂睡眠，避免频繁报错
                time.sleep(1)
        logger.info("停止监听串口数据")
    
    def start_listening(self) -> None:
        """
        启动串口监听线程
        """
        if not self.listen_running:
            self.listen_running = True
            # 创建并启动监听线程
            self.listen_thread = threading.Thread(target=self._listen_serial, daemon=True)
            self.listen_thread.start()
            logger.info("串口监听线程已启动")
    
    def stop_listening(self) -> None:
        """
        停止串口监听线程
        """
        if self.listen_running:
            self.listen_running = False
            # 等待线程结束
            if self.listen_thread:
                self.listen_thread.join(timeout=1.0)
            logger.info("串口监听线程已停止")
    
    def connect(self) -> bool:
        """
        连接到电刺激设备
        
        返回:
            bool: 连接成功返回True，否则返回False
        """
        try:
            self.ser = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=self.timeout,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                bytesize=serial.EIGHTBITS
            )
            
            # 等待设备初始化
            time.sleep(3.0)
            self.is_connected = True
            logger.info(f"成功连接到电刺激设备，端口: {self.port}")
            
            # 启动串口监听线程
            self.start_listening()
            return True
        except Exception as e:
            logger.error(f"连接电刺激设备失败: {str(e)}")
            self.is_connected = False
            return False
    
    def disconnect(self) -> None:
        """
        断开与电刺激设备的连接
        """
        # 停止串口监听线程
        self.stop_listening()
        
        if self.ser and self.ser.is_open:
            try:
                # 断开前关闭所有通道
                self.set_channels_state(False, False)
                self.ser.close()
                logger.info("已断开与电刺激设备的连接")
            except Exception as e:
                logger.error(f"断开连接时发生错误: {str(e)}")
        self.is_connected = False
    
    def send_command(self) -> bool:
        """
        发送控制命令到电刺激设备
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        if not self.is_connected or not self.ser.is_open:
            logger.error("未连接到电刺激设备，无法发送命令")
            return False
        
        try:
            # 发送数据包
            command = bytearray(self.packet)
            self.ser.write(command)
            logger.debug(f"发送命令: {[hex(b) for b in command]}")
            
            # 等待设备响应（如果设备有响应）
            time.sleep(0.1)
            if self.ser.in_waiting > 0:
                response = self.ser.read_all()
                logger.debug(f"设备响应: {response}")
            
            return True
        except PermissionError as e:
            if "拒绝访问" in str(e) or "PermissionError" in str(e):
                logger.error(f"发送命令失败: {str(e)}")
                logger.error("错误原因分析：")
                logger.error("1. 串口可能已被其他程序占用（如Arduino IDE的串口监视器）")
                logger.error("2. 当前用户可能没有足够的权限访问串口设备")
                logger.error("3. 设备可能没有正确连接或连接不稳定")
                logger.error("解决方法：")
                logger.error("1. 关闭所有可能占用该串口的程序，特别是Arduino IDE的串口监视器")
                logger.error("2. 以管理员身份运行Python程序")
                logger.error("3. 检查设备连接，尝试重新插拔USB线")
                logger.error("4. 确认选择了正确的串口端口")
            else:
                logger.error(f"发送命令失败: {str(e)}")
            return False
        except Exception as e:
            logger.error(f"发送命令失败: {str(e)}")
            logger.error("错误原因可能是：")
            logger.error("1. 串口已被其他程序占用")
            logger.error("2. 设备连接不稳定")
            logger.error("3. 选择了错误的串口端口")
            return False
    
    def set_channels_state(self, ch1_state: bool, ch2_state: bool) -> bool:
        """
        设置通道的开启/关闭状态
        
        参数:
            ch1_state: 通道1状态，True为开启，False为关闭
            ch2_state: 通道2状态，True为开启，False为关闭
        
        返回:
            bool: 设置成功返回True，否则返回False
        """
        # 更新数据包中的通道状态
        self.packet[10] = 0x01 if ch1_state else 0x00  # 通道1状态
        self.packet[11] = 0x01 if ch2_state else 0x00  # 通道2状态
        
        # 发送命令
        return self.send_command()
    
    def set_intensity(self, ch1_intensity: int, ch2_intensity: int) -> bool:
        """
        设置通道的刺激强度
        
        参数:
            ch1_intensity: 通道1强度，范围0-255
            ch2_intensity: 通道2强度，范围0-255
        
        返回:
            bool: 设置成功返回True，否则返回False
        """
        # 验证强度范围
        if not (0 <= ch1_intensity <= 255) or not (0 <= ch2_intensity <= 255):
            logger.error("强度值超出范围(0-255)")
            return False
        
        # 更新数据包中的强度值
        # 只更新位置12-13，这是设备实际控制强度的位置
        self.packet[12] = ch1_intensity  # 通道1强度（8位，实际控制位置）
        self.packet[13] = ch2_intensity  # 通道2强度（8位，实际控制位置）
        
        # 发送命令
        return self.send_command()
    
    def set_frequency(self, frequency: int) -> bool:
        """
        设置刺激频率
        
        参数:
            frequency: 频率值，单位Hz
        
        返回:
            bool: 设置成功返回True，否则返回False
        """
        # 根据协议，频率参数可能位于数据包的不同位置
        # 基于Arduino代码分析，频率参数可能在第3-4字节和第7-8字节
        # 需要根据实际设备协议调整
        try:
            # 将频率转换为两个字节（假设为小端格式）
            freq_high = (frequency >> 8) & 0xFF
            freq_low = frequency & 0xFF
            
            # 更新数据包中的频率值（通道1和通道2使用相同频率）
            self.packet[2] = freq_high  # 通道1频率高字节
            self.packet[3] = freq_low   # 通道1频率低字节
            self.packet[6] = freq_high  # 通道2频率高字节
            self.packet[7] = freq_low   # 通道2频率低字节
            
            # 发送命令
            return self.send_command()
        except Exception as e:
            logger.error(f"设置频率失败: {str(e)}")
            return False
    
    def set_pulse_width(self, pulse_width: int) -> bool:
        """
        设置脉冲宽度
        
        参数:
            pulse_width: 脉冲宽度，单位ms
        
        返回:
            bool: 设置成功返回True，否则返回False
        """
        # 根据协议，脉冲宽度参数可能位于数据包的不同位置
        # 基于Arduino代码分析，脉冲宽度参数可能在第5-6字节和第9-10字节
        try:
            # 将脉冲宽度转换为两个字节（假设为小端格式）
            pw_high = (pulse_width >> 8) & 0xFF
            pw_low = pulse_width & 0xFF
            
            # 更新数据包中的脉冲宽度值（通道1和通道2使用相同脉冲宽度）
            self.packet[4] = pw_high  # 通道1脉冲宽度高字节
            self.packet[5] = pw_low   # 通道1脉冲宽度低字节
            self.packet[8] = pw_high  # 通道2脉冲宽度高字节
            self.packet[9] = pw_low   # 通道2脉冲宽度低字节
            
            # 发送命令
            return self.send_command()
        except Exception as e:
            logger.error(f"设置脉冲宽度失败: {str(e)}")
            return False
    
    def set_waveform(self, waveform: int) -> bool:
        """
        设置刺激波形
        
        参数:
            waveform: 波形类型，0-多种波形（具体取决于设备）
                     0: 方波（默认）
                     1: 正弦波
                     2: 三角波
        
        返回:
            bool: 设置成功返回True，否则返回False
        """
        # 根据Arduino代码分析，当前设备协议中可能不包含波形设置参数
        # 数据包格式: [0xFA, 0x01, 0x61, 0x94, 0x00, 0x14, 0x61, 0x94, 0x00, 0x14, ch1_state, ch2_state, ch1_intensity, ch2_intensity, 0xAF]
        # 目前没有明确的波形设置位置，可能需要设备支持扩展协议
        
        # 记录波形设置请求
        waveform_names = {0: "方波", 1: "正弦波", 2: "三角波"}
        waveform_name = waveform_names.get(waveform, f"未知波形({waveform})")
        
        # 注意：当前设备协议中没有明确的波形设置参数
        # 如果设备支持波形设置，需要根据实际协议调整数据包格式
        logger.info(f"波形设置: {waveform_name} - 注意：当前设备协议可能不支持波形设置，此设置可能不会生效")
        
        # 对于当前设备，波形设置可能需要通过修改数据包中的特定字节来实现
        # 如果您知道设备协议中波形设置的具体位置，请修改以下代码
        
        # 示例：如果波形设置在数据包的第1字节
        # self.packet[1] = waveform
        
        return True
    
    def start_stimulation(self, ch1: bool = True, ch2: bool = True) -> bool:
        """
        开始电刺激
        
        参数:
            ch1: 是否开启通道1，默认为True
            ch2: 是否开启通道2，默认为True
        
        返回:
            bool: 启动成功返回True，否则返回False
        """
        result = self.set_channels_state(ch1, ch2)
        if result:
            logger.info(f"已启动电刺激，通道1: {'开启' if ch1 else '关闭'}, 通道2: {'开启' if ch2 else '关闭'}")
        return result
    
    def stop_stimulation(self) -> bool:
        """
        停止电刺激（关闭所有通道）
        
        返回:
            bool: 停止成功返回True，否则返回False
        """
        result = self.set_channels_state(False, False)
        if result:
            logger.info("已停止电刺激，所有通道已关闭")
        return result
    
    def get_current_settings(self) -> Dict[str, any]:
        """
        获取当前设置
        
        返回:
            Dict: 包含当前设置的字典
        """
        # 从数据包中提取当前设置
        settings = {
            'ch1_state': bool(self.packet[10]),
            'ch2_state': bool(self.packet[11]),
            'ch1_intensity': self.packet[12],  # 通道1强度（8位，位置12）
            'ch2_intensity': self.packet[13],  # 通道2强度（8位，位置13）
            'ch1_frequency': (self.packet[4] << 8) | self.packet[5],  # 通道1脉冲宽度
            'ch2_frequency': (self.packet[8] << 8) | self.packet[9],  # 通道2脉冲宽度
            'ch1_pulse_width': (self.packet[4] << 8) | self.packet[5],  # 通道1脉冲宽度
            'ch2_pulse_width': (self.packet[8] << 8) | self.packet[9]  # 通道2脉冲宽度
        }
        return settings
    
    def __del__(self):
        """
        析构函数，确保断开连接
        """
        self.disconnect()

# 测试代码
if __name__ == "__main__":
    # 创建电刺激控制器实例
    stim_controller = StimulationController(port='COM3')  # 根据实际端口调整
    
    # 连接设备
    if stim_controller.connect():
        try:
            # 获取当前设置
            current_settings = stim_controller.get_current_settings()
            print(f"当前设置: {current_settings}")
            
            # 设置参数
            stim_controller.set_frequency(100)  # 设置频率为100Hz
            stim_controller.set_pulse_width(20)  # 设置脉冲宽度为20ms
            stim_controller.set_intensity(30, 50)  # 设置通道1强度30，通道2强度50
            
            # 启动通道1，关闭通道2
            stim_controller.start_stimulation(ch1=True, ch2=False)
            time.sleep(5)
            
            # 关闭通道1，启动通道2
            stim_controller.set_channels_state(False, True)
            time.sleep(5)
            
            # 启动所有通道
            stim_controller.start_stimulation(ch1=True, ch2=True)
            time.sleep(5)
            
            # 停止刺激
            stim_controller.stop_stimulation()
            
        except KeyboardInterrupt:
            print("\n测试被中断")
            stim_controller.stop_stimulation()
        finally:
            # 断开连接
            stim_controller.disconnect()
    else:
        print("无法连接到电刺激设备")
