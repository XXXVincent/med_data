#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
简化版测试脚本，用于测试Arduino的命令接收情况
"""

import serial
import time
import sys

# 配置
PORT = 'COM4'
BAUDRATE = 115200
TIMEOUT = 1
COMMAND = "START"
TEST_DURATION = 30

print(f"测试配置:")
print(f"  串口: {PORT}")
print(f"  波特率: {BAUDRATE}")
print(f"  命令: {COMMAND}")
print(f"  测试时长: {TEST_DURATION}秒")
print("="*50)

try:
    # 连接串口
    ser = serial.Serial(
        port=PORT,
        baudrate=BAUDRATE,
        timeout=TIMEOUT,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        bytesize=serial.EIGHTBITS
    )
    
    print(f"成功连接到串口: {PORT}")
    print(f"串口配置: {ser}")
    
    # 清空缓冲区
    ser.flushInput()
    ser.flushOutput()
    
    # 发送命令
    command_str = f"{COMMAND}\r\n"
    command_bytes = command_str.encode('utf-8')
    
    print(f"\n第1次发送命令: {COMMAND}")
    print(f"发送的字节: {command_bytes}")
    print(f"字节数: {len(command_bytes)}")
    
    bytes_sent = ser.write(command_bytes)
    print(f"实际发送的字节数: {bytes_sent}")
    
    # 强制刷新输出
    ser.flush()
    
    # 读取响应
    print(f"\n开始读取响应 ({TEST_DURATION}秒):")
    print("-"*30)
    
    start_time = time.time()
    response_count = 0
    last_response_time = time.time()
    
    while time.time() - start_time < TEST_DURATION:
        # 读取所有可用数据
        if ser.in_waiting > 0:
            data = ser.read_all()
            response_count += 1
            last_response_time = time.time()
            
            print(f"\n响应 #{response_count} ({len(data)}字节):")
            print(f"原始字节: {data}")
            
            try:
                decoded = data.decode('utf-8', errors='ignore')
                print(f"解码后: {repr(decoded)}")
                # 逐行打印，方便查看
                lines = decoded.split('\n')
                print(f"响应行数: {len(lines)}")
                for i, line in enumerate(lines):
                    print(f"  行{i+1}: {repr(line)}")
            except Exception as e:
                print(f"解码失败: {e}")
            
            print("-"*30)
        
        # 每5秒发送一次命令
        if time.time() - last_response_time > 5:
            print(f"\n第{int((time.time() - start_time)/5)+1}次发送命令: {COMMAND}")
            ser.write(command_bytes)
            ser.flush()
            last_response_time = time.time()
        
        # 短暂延迟
        time.sleep(0.1)
    
    print(f"\n测试结束，共接收 {response_count} 个响应")
    
    # 关闭串口
    ser.close()
    print(f"\n已关闭串口: {PORT}")
    
except Exception as e:
    print(f"错误: {e}")
    print(f"错误类型: {type(e).__name__}")
    import traceback
    traceback.print_exc()

print("\n测试完成")
print(f"Python版本: {sys.version}")
print(f"PySerial版本: {serial.VERSION}")