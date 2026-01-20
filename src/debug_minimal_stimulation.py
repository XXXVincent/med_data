#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最简化版电刺激调试脚本
用于与最简化版Arduino固件通信
"""

import serial
import time
import logging

# 设置日志级别为INFO，简洁显示信息
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')
logger = logging.getLogger('debug_minimal_stimulation')

class MinimalStimulationDebugger:
    """最简化版电刺激调试器"""
    
    def __init__(self, port='COM3', baudrate=115200, timeout=1):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.ser = None
    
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
    
    def send_command(self, command):
        """发送命令"""
        if not self.ser or not self.ser.is_open:
            logger.error("未连接到设备，无法发送命令")
            return False
        
        try:
            # 构建命令
            full_command = f"{command}\n"
            
            logger.info(f"发送命令: {command}")
            
            # 发送命令
            command_bytes = full_command.encode('utf-8')
            bytes_sent = self.ser.write(command_bytes)
            
            # 等待并读取响应
            time.sleep(0.3)
            response = b""
            while self.ser.in_waiting > 0:
                response += self.ser.read_all()
                time.sleep(0.1)
            
            if response:
                response_str = response.decode('utf-8', errors='ignore').strip()
                for line in response_str.split('\n'):
                    if line.strip():
                        logger.info(f"响应: {line.strip()}")
            
            return True
        except Exception as e:
            logger.error(f"发送命令失败: {str(e)}")
            return False
    
    def start_stimulation(self):
        """启动刺激"""
        return self.send_command("START")
    
    def stop_stimulation(self):
        """停止刺激"""
        return self.send_command("STOP")

# 主函数，用于直接运行脚本
if __name__ == "__main__":
    import argparse
    
    # 创建命令行参数解析器
    parser = argparse.ArgumentParser(description='最简化版电刺激调试脚本')
    parser.add_argument('-p', '--port', type=str, default='COM3', help='串口端口，默认COM3')
    parser.add_argument('-a', '--action', type=str, default='start', choices=['start', 'stop', 'test'], help='操作：start（启动）、stop（停止）、test（测试启动+停止）')
    parser.add_argument('-t', '--duration', type=int, default=5, help='测试模式下的持续时间（秒），默认5秒')
    
    args = parser.parse_args()
    
    # 创建调试器实例
    debugger = MinimalStimulationDebugger(port=args.port)
    
    try:
        # 连接设备
        if debugger.connect():
            logger.info("="*50)
            
            if args.action == 'start':
                # 启动刺激
                debugger.start_stimulation()
            elif args.action == 'stop':
                # 停止刺激
                debugger.stop_stimulation()
            elif args.action == 'test':
                # 测试模式：启动->等待->停止
                logger.info(f"测试模式：启动刺激，持续{args.duration}秒后停止")
                debugger.start_stimulation()
                time.sleep(args.duration)
                debugger.stop_stimulation()
            
            logger.info("="*50)
            logger.info("操作完成")
            logger.info("="*50)
            
    except KeyboardInterrupt:
        logger.info("操作被中断")
    finally:
        # 确保断开连接
        debugger.disconnect()