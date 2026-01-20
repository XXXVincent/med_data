#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
实时电刺激控制脚本
用于与实时控制版Arduino固件通信
支持实时开启和关闭刺激通道
"""

import serial
import time
import logging
import threading

# 设置日志级别为INFO，只显示关键信息
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger('real_time_stimulation_control')

class RealTimeStimulationController:
    """实时电刺激控制器"""
    
    def __init__(self, port='COM3', baudrate=115200, timeout=1):
        """初始化控制器"""
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.ser = None
        self.is_connected = False
        self.listen_thread = None
        self.listen_running = False
    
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
            self.is_connected = True
            logger.info(f"成功连接到串口: {self.port}")
            return True
        except Exception as e:
            logger.error(f"连接失败: {str(e)}")
            self.is_connected = False
            return False
    
    def disconnect(self):
        """断开串口连接"""
        if self.is_connected and self.ser:
            try:
                self.listen_running = False
                if self.listen_thread and self.listen_thread.is_alive():
                    self.listen_thread.join(timeout=1.0)
                self.ser.close()
                self.is_connected = False
                logger.info(f"已断开串口连接: {self.port}")
            except Exception as e:
                logger.error(f"断开连接失败: {str(e)}")
    
    def send_command(self, command):
        """发送命令到设备"""
        if not self.is_connected or not self.ser:
            logger.error("未连接到设备，无法发送命令")
            return False
        
        try:
            # 添加换行符作为命令结束标志
            full_command = f"{command}\n"
            logger.info(f"发送命令: {command}")
            
            # 发送命令
            self.ser.write(full_command.encode('utf-8'))
            return True
        except Exception as e:
            logger.error(f"发送命令失败: {str(e)}")
            return False
    
    def listen_serial(self):
        """监听串口数据"""
        logger.info("开始监听串口数据...")
        while self.listen_running and self.is_connected and self.ser:
            try:
                if self.ser.in_waiting > 0:
                    # 读取一行数据
                    data = self.ser.readline()
                    if data:
                        # 解码数据
                        data_str = data.decode('utf-8', errors='ignore').strip()
                        logger.info(f"设备响应: {data_str}")
                # 短暂延迟，减少CPU占用
                time.sleep(0.1)
            except Exception as e:
                logger.error(f"监听串口数据失败: {str(e)}")
                time.sleep(1.0)
        logger.info("停止监听串口数据")
    
    def start_listening(self):
        """开始监听串口数据"""
        if not self.is_connected or not self.ser:
            logger.error("未连接到设备，无法开始监听")
            return False
        
        self.listen_running = True
        self.listen_thread = threading.Thread(target=self.listen_serial)
        self.listen_thread.daemon = True
        self.listen_thread.start()
        return True
    
    def stop_listening(self):
        """停止监听串口数据"""
        self.listen_running = False
        if self.listen_thread and self.listen_thread.is_alive():
            self.listen_thread.join(timeout=1.0)
    
    # 快捷方法：开启通道1
    def ch1_on(self):
        return self.send_command("CH1_ON")
    
    # 快捷方法：关闭通道1
    def ch1_off(self):
        return self.send_command("CH1_OFF")
    
    # 快捷方法：开启通道2
    def ch2_on(self):
        return self.send_command("CH2_ON")
    
    # 快捷方法：关闭通道2
    def ch2_off(self):
        return self.send_command("CH2_OFF")
    
    # 快捷方法：开启所有通道
    def all_on(self):
        return self.send_command("ALL_ON")
    
    # 快捷方法：关闭所有通道
    def all_off(self):
        return self.send_command("ALL_OFF")
    
    # 快捷方法：设置通道1强度
    def set_intensity1(self, intensity):
        return self.send_command(f"INT1:{intensity}")
    
    # 快捷方法：设置通道2强度
    def set_intensity2(self, intensity):
        return self.send_command(f"INT2:{intensity}")
    
    # 快捷方法：查询状态
    def get_status(self):
        return self.send_command("STATUS")

def show_help():
    """显示帮助信息"""
    print("=" * 60)
    print("实时电刺激控制脚本")
    print("=" * 60)
    print("支持的命令：")
    print("  ch1_on      - 开启通道1")
    print("  ch1_off     - 关闭通道1")
    print("  ch2_on      - 开启通道2")
    print("  ch2_off     - 关闭通道2")
    print("  all_on      - 开启所有通道")
    print("  all_off     - 关闭所有通道")
    print("  int1 <val>  - 设置通道1强度（0-255）")
    print("  int2 <val>  - 设置通道2强度（0-255）")
    print("  status      - 查询当前状态")
    print("  help        - 显示帮助信息")
    print("  exit        - 退出程序")
    print("=" * 60)

def main():
    """主函数"""
    import argparse
    
    # 创建命令行参数解析器
    parser = argparse.ArgumentParser(description='实时电刺激控制脚本')
    parser.add_argument('-p', '--port', type=str, default='COM3', help='串口端口，默认COM3')
    
    args = parser.parse_args()
    
    # 创建控制器实例
    controller = RealTimeStimulationController(port=args.port)
    
    try:
        # 连接设备
        if controller.connect():
            # 开始监听串口数据
            controller.start_listening()
            
            print("=" * 60)
            print(f"实时电刺激控制脚本已启动")
            print(f"串口端口: {args.port}")
            print("输入 'help' 查看支持的命令")
            print("=" * 60)
            
            # 进入命令循环
            while True:
                # 获取用户输入
                try:
                    user_input = input("请输入命令: ").strip()
                except KeyboardInterrupt:
                    print("\n检测到中断，正在退出...")
                    break
                
                # 处理用户输入
                if user_input.lower() == 'exit':
                    break
                elif user_input.lower() == 'help':
                    show_help()
                elif user_input.lower() == 'ch1_on':
                    controller.ch1_on()
                elif user_input.lower() == 'ch1_off':
                    controller.ch1_off()
                elif user_input.lower() == 'ch2_on':
                    controller.ch2_on()
                elif user_input.lower() == 'ch2_off':
                    controller.ch2_off()
                elif user_input.lower() == 'all_on':
                    controller.all_on()
                elif user_input.lower() == 'all_off':
                    controller.all_off()
                elif user_input.lower().startswith('int1 '):
                    try:
                        val = int(user_input.split()[1])
                        if 0 <= val <= 255:
                            controller.set_intensity1(val)
                        else:
                            print("强度值必须在0-255范围内")
                    except (ValueError, IndexError):
                        print("命令格式错误，正确格式：int1 <val> （val范围：0-255）")
                elif user_input.lower().startswith('int2 '):
                    try:
                        val = int(user_input.split()[1])
                        if 0 <= val <= 255:
                            controller.set_intensity2(val)
                        else:
                            print("强度值必须在0-255范围内")
                    except (ValueError, IndexError):
                        print("命令格式错误，正确格式：int2 <val> （val范围：0-255）")
                elif user_input.lower() == 'status':
                    controller.get_status()
                elif user_input:
                    # 直接发送原始命令
                    controller.send_command(user_input)
                else:
                    continue
    finally:
        # 确保断开连接
        controller.disconnect()
    
    logger.info("程序已退出")

if __name__ == "__main__":
    main()
