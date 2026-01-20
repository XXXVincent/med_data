#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
简化版电刺激调试脚本
用于与简化版Arduino固件通信
"""

import serial
import time
import logging
import signal
import sys

# 设置日志级别为DEBUG，显示所有调试信息
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger('debug_stimulation')

class SimpleStimulationDebugger:
    """简化版电刺激调试器"""
    
    def __init__(self, port='COM3', baudrate=115200, timeout=1):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.ser = None
        
        # 基础命令格式：[0xFA, 0x01, 0x61, 0x94, 0x00, 0x14, 0x61, 0x94, 0x00, 0x14, ch1_state, ch2_state, ch1_intensity, ch2_intensity, 0xAF]
        self.base_command = [
            0xFA, 0x01, 0x61, 0x94, 0x00, 0x14, 0x61, 0x94, 0x00, 0x14,
            0x00, 0x00, 0x14, 0x28, 0xAF  # 默认：关闭所有通道，通道1强度20，通道2强度40
        ]
    
    def connect(self):
        """连接到串口设备"""
        try:
            logger.info(f"尝试连接到串口: {self.port}")
            self.ser = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=self.timeout,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                bytesize=serial.EIGHTBITS
            )
            logger.info(f"成功连接到串口: {self.port}")
            return True
        except Exception as e:
            logger.error(f"连接失败: {str(e)}")
            return False
    
    def disconnect(self):
        """断开串口连接"""
        if self.ser and self.ser.is_open:
            try:
                self.ser.close()
                logger.info(f"已断开串口连接: {self.port}")
            except Exception as e:
                logger.error(f"断开连接失败: {str(e)}")
    
    def send_command(self, ch1_state=False, ch2_state=False, ch1_intensity=30, ch2_intensity=50):
        """发送刺激命令"""
        if not self.ser or not self.ser.is_open:
            logger.error("未连接到设备，无法发送命令")
            return False
        
        try:
            # 构建命令
            command = self.base_command.copy()
            command[10] = 0x01 if ch1_state else 0x00  # 通道1状态
            command[11] = 0x01 if ch2_state else 0x00  # 通道2状态
            # 只更新位置12-13，这是设备实际控制强度的位置
            command[12] = ch1_intensity & 0xFF  # 通道1强度（8位，实际控制位置）
            command[13] = ch2_intensity & 0xFF  # 通道2强度（8位，实际控制位置）
            
            # 转换为字节数组
            command_bytes = bytearray(command)
            
            logger.info(f"准备发送命令 - 通道1: {'开启' if ch1_state else '关闭'}, 强度: {ch1_intensity} | 通道2: {'开启' if ch2_state else '关闭'}, 强度: {ch2_intensity}")
            logger.debug(f"命令字节: {[hex(b) for b in command_bytes]}")
            logger.debug(f"命令十六进制字符串: {' '.join([f'{b:02X}' for b in command_bytes])}")
            
            # 发送命令
            bytes_sent = self.ser.write(command_bytes)
            logger.info(f"发送成功，发送字节数: {bytes_sent}")
            
            # 等待并读取响应
            time.sleep(0.1)
            if self.ser.in_waiting > 0:
                response = self.ser.read_all()
                logger.info(f"接收到响应: {response}")
                logger.info(f"响应十六进制: {[hex(b) for b in response]}")
                
                # 尝试解码为字符串
                try:
                    response_str = response.decode('utf-8', errors='ignore')
                    logger.info(f"响应字符串: {response_str}")
                except:
                    pass
            
            return True
        except Exception as e:
            logger.error(f"发送命令失败: {str(e)}")
            return False
    
    def start_stimulation(self, channel=1, intensity=30):
        """启动单个通道的刺激"""
        if channel == 1:
            return self.send_command(ch1_state=True, ch2_state=False, ch1_intensity=intensity, ch2_intensity=0)
        elif channel == 2:
            return self.send_command(ch1_state=False, ch2_state=True, ch1_intensity=0, ch2_intensity=intensity)
        else:
            logger.error(f"无效的通道号: {channel}，请使用1或2")
            return False
    
    def stop_stimulation(self):
        """停止所有通道的刺激"""
        return self.send_command(ch1_state=False, ch2_state=False, ch1_intensity=0, ch2_intensity=0)

# 主函数，用于直接运行脚本
if __name__ == "__main__":
    import argparse
    
    # 创建命令行参数解析器
    parser = argparse.ArgumentParser(description='简化版电刺激调试脚本')
    parser.add_argument('-p', '--port', type=str, default='COM3', help='串口端口，默认COM3')
    parser.add_argument('-c', '--channel', type=int, default=1, choices=[1, 2], help='通道号，1或2，默认1')
    parser.add_argument('-i', '--intensity', type=int, default=30, help='刺激强度，0-255，默认30')
    parser.add_argument('-t', '--duration', type=int, default=5, help='刺激持续时间（秒），默认5秒')
    
    args = parser.parse_args()
    
    # 创建调试器实例
    debugger = SimpleStimulationDebugger(port=args.port)
    
    # 定义信号处理函数，用于处理Ctrl+C中断
    def signal_handler(sig, frame):
        logger.info("\n检测到Ctrl+C中断信号，正在停止刺激...")
        # 发送停止命令
        if debugger.stop_stimulation():
            logger.info("已成功停止刺激")
        else:
            logger.error("停止刺激失败")
        # 断开连接
        debugger.disconnect()
        sys.exit(0)
    
    # 注册信号处理函数，处理SIGINT信号（Ctrl+C）
    signal.signal(signal.SIGINT, signal_handler)
    
    try:
        # 连接设备
        if debugger.connect():
            logger.info("="*50)
            logger.info(f"开始测试 - 通道: {args.channel}, 强度: {args.intensity}, 持续时间: {args.duration}秒")
            logger.info("提示：按Ctrl+C可以随时中断测试")
            logger.info("="*50)
            
            # 发送启动命令
            if debugger.start_stimulation(channel=args.channel, intensity=args.intensity):
                logger.info(f"刺激已启动，将持续{args.duration}秒...")
                
                # 等待指定时间
                time.sleep(args.duration)
                
                # 发送停止命令
                if debugger.stop_stimulation():
                    logger.info("刺激已停止")
                else:
                    logger.error("停止刺激失败")
            else:
                logger.error("启动刺激失败")
            
            logger.info("="*50)
            logger.info("测试结束")
            logger.info("="*50)
            
    except KeyboardInterrupt:
        logger.info("\n检测到Ctrl+C中断，正在停止刺激...")
        # 发送停止命令
        if debugger.stop_stimulation():
            logger.info("已成功停止刺激")
        else:
            logger.error("停止刺激失败")
    except Exception as e:
        logger.error(f"测试过程中发生错误: {str(e)}")
    finally:
        # 确保断开连接
        debugger.disconnect()