#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
电刺激任务控制脚本
用于控制Arduino固件中的刺激任务
"""

import serial
import time
import logging

# 设置日志级别为DEBUG，便于调试
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger('task_control')

class StimulationTaskController:
    """
    电刺激任务控制器
    用于控制Arduino固件中的刺激任务
    """
    
    def __init__(self, port='COM3', baudrate=115200, timeout=1):
        """
        初始化控制器
        
        参数:
            port: 串口端口
            baudrate: 波特率
            timeout: 超时时间
        """
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.ser = None
        self.is_connected = False
        self.stimulation_start_time = None  # 刺激开始时间
        self.total_duration = None  # 整体刺激总持续时间（秒）
    
    def connect(self):
        """
        连接到Arduino设备
        
        返回:
            bool: 连接成功返回True，否则返回False
        """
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
            
            # 等待Arduino完成初始化和发送启动信息
            logger.info("等待Arduino完成初始化...")
            time.sleep(2)  # 等待2秒
            
            # 清空初始启动信息，避免干扰后续命令
            self.ser.flushInput()
            logger.info("Arduino初始化完成")
            
            return True
        except Exception as e:
            logger.error(f"连接失败: {str(e)}")
            self.is_connected = False
            return False
    
    def disconnect(self):
        """
        断开与Arduino设备的连接
        """
        if self.ser and self.is_connected:
            try:
                self.ser.close()
                self.is_connected = False
                logger.info(f"已断开串口连接: {self.port}")
            except Exception as e:
                logger.error(f"断开连接失败: {str(e)}")
    
    def send_command(self, command, listen=True, listen_duration=None):
        """
        发送命令到Arduino设备，并可选地持续监听返回信息
        
        参数:
            command: 要发送的命令 (START 或 STOP)
            listen: 是否持续监听返回信息，默认为True
            listen_duration: 监听持续时间（秒），None表示一直监听直到用户中断
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        if not self.is_connected or not self.ser.is_open:
            logger.error("未连接到设备，无法发送命令")
            return False
        
        try:
            # 构建完整命令（添加CRLF换行符）
            full_command = f"{command}\r\n"
            logger.info(f"发送命令: {command}")
            logger.debug(f"发送的原始字节: {[hex(b) for b in full_command.encode('utf-8')]}")
            
            # 发送命令
            command_bytes = full_command.encode('utf-8')
            bytes_sent = self.ser.write(command_bytes)
            logger.debug(f"实际发送的字节数: {bytes_sent}")
            
            # 强制刷新输出，确保命令发送出去
            self.ser.flush()
            
            # 等待并读取初始响应
            time.sleep(0.3)
            response = b""
            while self.ser.in_waiting > 0:
                response += self.ser.read_all()
                time.sleep(0.1)
            
            if response:
                logger.debug(f"接收到的原始响应字节: {[hex(b) for b in response]}")
                response_str = response.decode('utf-8', errors='ignore').strip()
                for line in response_str.split('\n'):
                    if line.strip():
                        logger.info(f"设备响应: {line.strip()}")
            
            # 持续监听返回信息
            if listen:
                logger.info("开始持续监听设备返回信息...")
                logger.info("按Ctrl+C停止监听并发送STOP命令")
                
                start_time = time.time()
                # 不使用内部try-except，让外部捕获KeyboardInterrupt
                while True:
                    # 检查是否超过监听持续时间
                    if listen_duration is not None and (time.time() - start_time) > listen_duration:
                        logger.info(f"监听时间已达{listen_duration}秒，停止监听")
                        break
                    
                    # 读取串口数据
                    if self.ser.in_waiting > 0:
                        data = self.ser.read_all()
                        if data:
                            data_str = data.decode('utf-8', errors='ignore')
                            for line in data_str.split('\n'):
                                if line.strip():
                                    logger.info(f"设备返回: {line.strip()}")
                    
                    # 短暂延迟，减少CPU占用
                    time.sleep(0.1)
                    
                    # 检查是否达到整体刺激总持续时间
                    if self.total_duration is not None and self.stimulation_start_time is not None:
                        elapsed_time = time.time() - self.stimulation_start_time
                        if elapsed_time > self.total_duration:
                            logger.info(f"整体刺激总持续时间已达{self.total_duration}秒，自动发送停止命令")
                            # 发送停止命令
                            self.send_command("STOP", listen=False, listen_duration=0)
                            logger.info("已发送停止命令，刺激任务已停止")
                            break
                    
                    # 检查是否需要停止（通过外部KeyboardInterrupt处理）
            
            return True
        except Exception as e:
            logger.error(f"发送命令失败: {str(e)}")
            return False
    
    def start_task(self, listen=True, listen_duration=None, total_duration=None):
        """
        开始执行刺激任务
        
        参数:
            listen: 是否持续监听返回信息，默认为True
            listen_duration: 监听持续时间（秒），None表示一直监听直到用户中断
            total_duration: 整体刺激总持续时间（秒），达到时长后自动停止
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        # 设置总持续时间
        self.total_duration = total_duration
        # 记录刺激开始时间
        self.stimulation_start_time = time.time()
        
        return self.send_command("START", listen=listen, listen_duration=listen_duration)
    
    def stop_task(self, listen=True, listen_duration=5):
        """
        停止执行刺激任务
        
        参数:
            listen: 是否持续监听返回信息，默认为True
            listen_duration: 监听持续时间（秒），默认为5秒
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        return self.send_command("STOP", listen=listen, listen_duration=listen_duration)
    
    def set_intensity(self, ch1, ch2, listen=True, listen_duration=3):
        """
        设置刺激强度
        
        参数:
            ch1: 通道1强度值
            ch2: 通道2强度值
            listen: 是否持续监听返回信息，默认为True
            listen_duration: 监听持续时间（秒），默认为3秒
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        command = f"SET_INTENSITY {ch1} {ch2}"
        # 强制监听，确保命令被正确处理
        return self.send_command(command, listen=True, listen_duration=listen_duration)
    
    def set_channels(self, ch1, ch2, listen=True, listen_duration=3):
        """
        设置通道开关状态
        
        参数:
            ch1: 通道1状态（0关闭，1开启）
            ch2: 通道2状态（0关闭，1开启）
            listen: 是否持续监听返回信息，默认为True
            listen_duration: 监听持续时间（秒），默认为3秒
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        command = f"SET_CHANNELS {ch1} {ch2}"
        # 强制监听，确保命令被正确处理
        return self.send_command(command, listen=True, listen_duration=listen_duration)
    
    def set_duration(self, duration, listen=True, listen_duration=3):
        """
        设置刺激持续时间
        
        参数:
            duration: 刺激持续时间（毫秒）
            listen: 是否持续监听返回信息，默认为True
            listen_duration: 监听持续时间（秒），默认为3秒
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        command = f"SET_DURATION {duration}"
        # 强制监听，确保命令被正确处理
        return self.send_command(command, listen=True, listen_duration=listen_duration)
    
    def set_delay(self, delay, listen=True, listen_duration=3):
        """
        设置序列间延迟
        
        参数:
            delay: 序列间延迟（毫秒）
            listen: 是否持续监听返回信息，默认为True
            listen_duration: 监听持续时间（秒），默认为3秒
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        command = f"SET_DELAY {delay}"
        # 强制监听，确保命令被正确处理
        return self.send_command(command, listen=True, listen_duration=listen_duration)
    
    def set_val(self, val1, val2, listen=True, listen_duration=3):
        """
        设置强度值（与SET_INTENSITY相同）
        
        参数:
            val1: 通道1强度值
            val2: 通道2强度值
            listen: 是否持续监听返回信息，默认为True
            listen_duration: 监听持续时间（秒），默认为3秒
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        command = f"SET_VAL {val1} {val2}"
        # 强制监听，确保命令被正确处理
        return self.send_command(command, listen=True, listen_duration=listen_duration)
    
    def get_status(self, listen=True, listen_duration=3):
        """
        获取当前设备状态
        
        参数:
            listen: 是否持续监听返回信息，默认为True
            listen_duration: 监听持续时间（秒），默认为3秒
        
        返回:
            bool: 发送成功返回True，否则返回False
        """
        command = "STATUS"
        return self.send_command(command, listen=listen, listen_duration=listen_duration)
    
    def listen_for_output(self, duration=30):
        """
        监听设备输出
        
        参数:
            duration: 监听持续时间（秒）
        """
        if not self.is_connected or not self.ser.is_open:
            logger.error("未连接到设备，无法监听输出")
            return
        
        logger.info(f"开始监听设备输出，持续{duration}秒...")
        start_time = time.time()
        
        try:
            while time.time() - start_time < duration:
                if self.ser.in_waiting > 0:
                    # 读取一行数据
                    line = self.ser.readline().decode('utf-8', errors='ignore').strip()
                    if line:
                        logger.info(f"设备输出: {line}")
                time.sleep(0.1)
        except KeyboardInterrupt:
            logger.info("监听被中断")
        except Exception as e:
            logger.error(f"监听失败: {str(e)}")
        
        logger.info("监听结束")

def main():
    """
    主函数
    """
    import argparse
    
    # 创建命令行参数解析器
    parser = argparse.ArgumentParser(description='电刺激任务控制脚本')
    parser.add_argument('-p', '--port', type=str, default='COM4', help='串口端口，默认COM4')
    parser.add_argument('-a', '--action', type=str, default='start', 
                       choices=['start', 'stop', 'listen', 'test', 'set-intensity', 'set-channels', 'set-duration', 'set-delay', 'set-val', 'status', 'config-start'], 
                       help='操作：start（开始任务）、stop（停止任务）、listen（监听输出）、test（测试模式）、set-intensity（设置强度）、set-channels（设置通道）、set-duration（设置持续时间）、set-delay（设置序列延迟）、set-val（设置强度值）、status（获取状态）、config-start（配置参数并开始任务）')
    parser.add_argument('-d', '--duration', type=int, default=30, help='操作持续时间（秒），默认30秒')
    parser.add_argument('--no-listen', action='store_true', help='不持续监听设备返回信息')
    parser.add_argument('--listen-duration', type=int, help='持续监听设备返回信息的时间（秒），默认一直监听直到用户中断')
    
    # 新增参数：用于设置强度、通道等
    parser.add_argument('--ch1', type=int, default=20, help='通道1强度值，默认20')
    parser.add_argument('--ch2', type=int, default=40, help='通道2强度值，默认40')
    parser.add_argument('--ch1-state', type=int, default=1, choices=[0, 1], help='通道1状态：0关闭，1开启，默认1')
    parser.add_argument('--ch2-state', type=int, default=1, choices=[0, 1], help='通道2状态：0关闭，1开启，默认1')
    parser.add_argument('--stim-duration', type=int, default=5000, help='刺激持续时间（毫秒），默认5000毫秒')
    parser.add_argument('--seq-delay', type=int, default=1000, help='序列间延迟（毫秒），默认1000毫秒')
    parser.add_argument('--total-duration', type=int, help='整体刺激总持续时间（秒），达到时长后自动停止')
    
    args = parser.parse_args()
    
    # 创建控制器实例
    controller = StimulationTaskController(port=args.port)
    
    try:
        # 连接设备
        if controller.connect():
            logger.info("="*60)
            
            listen = not args.no_listen
            listen_duration = args.listen_duration
            
            if args.action == 'start':
                # 开始任务
                controller.start_task(listen=listen, listen_duration=listen_duration, total_duration=args.total_duration)
                if not listen:
                    logger.info("已发送开始命令，刺激任务已启动（未开启持续监听）")
                
            elif args.action == 'stop':
                # 停止任务
                controller.stop_task(listen=listen, listen_duration=listen_duration or 5)  # 停止命令默认监听5秒
                if not listen:
                    logger.info("已发送停止命令，刺激任务已停止（未开启持续监听）")
                
            elif args.action == 'listen':
                # 监听输出
                controller.listen_for_output(duration=args.duration)
                
            elif args.action == 'test':
                # 测试模式：启动->等待->停止
                logger.info("测试模式：启动刺激任务")
                controller.start_task(listen=False, total_duration=args.total_duration)  # 测试模式下，启动时不持续监听
                logger.info(f"等待{args.duration}秒...")
                time.sleep(args.duration)
                logger.info("停止刺激任务")
                controller.stop_task(listen=listen, listen_duration=listen_duration or 5)
                
            elif args.action == 'set-intensity':
                # 设置刺激强度
                logger.info(f"设置刺激强度：通道1={args.ch1}, 通道2={args.ch2}")
                controller.set_intensity(args.ch1, args.ch2, listen=listen, listen_duration=listen_duration or 3)
                
            elif args.action == 'set-channels':
                # 设置通道开关状态
                logger.info(f"设置通道状态：通道1={'开启' if args.ch1_state else '关闭'}, 通道2={'开启' if args.ch2_state else '关闭'}")
                controller.set_channels(args.ch1_state, args.ch2_state, listen=listen, listen_duration=listen_duration or 3)
                
            elif args.action == 'set-duration':
                # 设置刺激持续时间
                logger.info(f"设置刺激持续时间：{args.stim_duration}毫秒")
                controller.set_duration(args.stim_duration, listen=listen, listen_duration=listen_duration or 3)
                
            elif args.action == 'set-delay':
                # 设置序列间延迟
                logger.info(f"设置序列间延迟：{args.seq_delay}毫秒")
                controller.set_delay(args.seq_delay, listen=listen, listen_duration=listen_duration or 3)
                
            elif args.action == 'set-val':
                # 设置强度值（与set-intensity相同）
                logger.info(f"设置强度值：通道1={args.ch1}, 通道2={args.ch2}")
                controller.set_val(args.ch1, args.ch2, listen=listen, listen_duration=listen_duration or 3)
                
            elif args.action == 'status':
                # 获取当前状态
                logger.info("获取设备当前状态")
                controller.get_status(listen=listen, listen_duration=listen_duration or 3)
            
            elif args.action == 'config-start':
                # 配置参数并开始任务（在同一个连接会话中）
                logger.info("开始配置参数并启动刺激任务")
                
                # 1. 设置强度值
                logger.info(f"1. 设置强度值：通道1={args.ch1}, 通道2={args.ch2}")
                controller.set_intensity(args.ch1, args.ch2, listen_duration=3)
                
                # 2. 设置通道状态
                logger.info(f"2. 设置通道状态：通道1={'开启' if args.ch1_state else '关闭'}, 通道2={'开启' if args.ch2_state else '关闭'}")
                controller.set_channels(args.ch1_state, args.ch2_state, listen_duration=3)
                
                # 3. 设置刺激持续时间
                logger.info(f"3. 设置刺激持续时间：{args.stim_duration}毫秒")
                controller.set_duration(args.stim_duration, listen_duration=3)
                
                # 4. 设置序列间延迟
                logger.info(f"4. 设置序列间延迟：{args.seq_delay}毫秒")
                controller.set_delay(args.seq_delay, listen_duration=3)
                
                # 5. 获取当前状态，验证设置是否生效
                logger.info("5. 获取当前状态，验证设置是否生效")
                controller.get_status(listen_duration=5)
                
                # 6. 启动刺激任务
                logger.info("6. 启动刺激任务")
                controller.start_task(listen=listen, listen_duration=listen_duration, total_duration=args.total_duration)
                if not listen:
                    logger.info("已发送开始命令，刺激任务已启动（未开启持续监听）")
            
            logger.info("="*60)
            logger.info("操作完成")
            logger.info("="*60)
            
    except KeyboardInterrupt:
        logger.info("操作被中断，正在执行停止命令...")
        # 执行停止命令
        controller.stop_task(listen=False, listen_duration=3)
        logger.info("已发送停止命令，刺激任务已停止")
    finally:
        # 确保断开连接
        controller.disconnect()

if __name__ == "__main__":
    main()