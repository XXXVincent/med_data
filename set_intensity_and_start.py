#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
在同一个连接会话中设置强度并启动刺激任务
避免Arduino重启导致参数丢失
"""

import sys
import os

# 添加src目录到路径
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from task_control import StimulationTaskController
import logging

# 设置日志级别为INFO，便于查看结果
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger('set_intensity_and_start')

def main():
    """
    主函数，在同一个连接会话中设置强度并启动刺激任务
    """
    import argparse
    
    # 创建命令行参数解析器
    parser = argparse.ArgumentParser(description='在同一个连接会话中设置强度并启动刺激任务')
    parser.add_argument('-p', '--port', type=str, default='COM4', help='串口端口，默认COM4')
    parser.add_argument('--ch1', type=int, default=30, help='通道1强度值，默认30')
    parser.add_argument('--ch2', type=int, default=1, help='通道2强度值，默认1')
    parser.add_argument('--listen-duration', type=int, default=10, help='监听持续时间（秒），默认10秒')
    
    args = parser.parse_args()
    
    # 创建控制器实例
    controller = StimulationTaskController(port=args.port)
    
    try:
        # 连接设备
        if controller.connect():
            logger.info("="*60)
            logger.info("设备连接成功，开始执行操作")
            
            # 1. 设置强度值
            logger.info(f"1. 设置强度值：通道1={args.ch1}, 通道2={args.ch2}")
            if controller.set_intensity(args.ch1, args.ch2, listen_duration=3):
                logger.info("强度设置命令发送成功")
            
            # 2. 获取当前状态，验证强度设置是否生效
            logger.info("\n2. 获取当前状态，验证强度设置是否生效")
            if controller.get_status(listen_duration=5):
                logger.info("状态获取命令发送成功")
            
            # 3. 启动刺激任务
            logger.info("\n3. 启动刺激任务")
            if controller.start_task(listen_duration=args.listen_duration):
                logger.info("刺激任务启动命令发送成功")
            
            logger.info("\n" + "="*60)
            logger.info("操作完成")
            logger.info("="*60)
        else:
            logger.error("设备连接失败，无法进行操作")
            return 1
            
    except KeyboardInterrupt:
        logger.info("操作被用户中断")
        # 确保停止刺激任务
        controller.stop_task(listen_duration=3)
    except Exception as e:
        logger.error(f"操作过程中发生错误: {str(e)}")
        # 确保停止刺激任务
        controller.stop_task(listen_duration=3)
        return 1
    finally:
        # 确保断开连接
        controller.disconnect()
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
