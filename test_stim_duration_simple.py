#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
简单测试刺激持续时间是否正确生效
"""

import sys
import os
import time

# 添加src目录到路径
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from task_control import StimulationTaskController
import logging

# 设置日志级别为INFO，便于查看结果
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger('test_stim_duration_simple')

def main():
    """
    主函数，简单测试刺激持续时间是否正确生效
    """
    try:
        # 等待1秒，确保端口被释放
        time.sleep(1)
        
        # 创建控制器实例，指定正确的端口
        controller = StimulationTaskController(port='COM4')
        
        # 连接设备
        if controller.connect():
            logger.info("="*60)
            logger.info("设备连接成功，开始测试刺激持续时间")
            
            # 直接发送SET_DURATION命令，查看是否正确响应
            stim_duration = 2000
            logger.info(f"发送命令：SET_DURATION {stim_duration}")
            if controller.send_command(f"SET_DURATION {stim_duration}", listen_duration=5):
                logger.info("SET_DURATION命令发送成功")
            
            logger.info("\n" + "="*60)
            logger.info("刺激持续时间测试完成")
            logger.info("="*60)
            
            # 断开连接
            controller.disconnect()
            return 0
        else:
            logger.error("设备连接失败，无法进行测试")
            return 1
            
    except KeyboardInterrupt:
        logger.info("测试被用户中断")
        return 0
    except Exception as e:
        logger.error(f"测试过程中发生错误: {str(e)}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
