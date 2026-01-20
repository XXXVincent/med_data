#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试刺激持续时间是否正确生效
"""

import sys
import os

# 添加src目录到路径
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from task_control import StimulationTaskController
import logging

# 设置日志级别为INFO，便于查看结果
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger('test_stim_duration')

def main():
    """
    主函数，测试刺激持续时间是否正确生效
    """
    # 创建控制器实例，指定正确的端口
    controller = StimulationTaskController(port='COM4')
    
    try:
        # 连接设备
        if controller.connect():
            logger.info("="*60)
            logger.info("设备连接成功，开始测试刺激持续时间")
            
            # 1. 设置刺激持续时间为2秒
            stim_duration = 2000
            logger.info(f"1. 设置刺激持续时间：{stim_duration}毫秒")
            controller.set_duration(stim_duration, listen_duration=3)
            
            # 2. 启动刺激任务，查看刺激执行时的持续时间
            logger.info("\n2. 启动刺激任务，查看刺激执行时的持续时间")
            # 只监听5秒，避免长时间运行
            if controller.start_task(listen_duration=5):
                logger.info("刺激任务启动命令发送成功")
            
            # 3. 停止刺激任务
            logger.info("\n3. 停止刺激任务")
            controller.stop_task(listen_duration=3)
            
            logger.info("\n" + "="*60)
            logger.info("刺激持续时间测试完成")
            logger.info("="*60)
        else:
            logger.error("设备连接失败，无法进行测试")
            return 1
            
    except KeyboardInterrupt:
        logger.info("测试被用户中断")
        # 确保停止刺激任务
        controller.stop_task(listen_duration=3)
    except Exception as e:
        logger.error(f"测试过程中发生错误: {str(e)}")
        # 确保停止刺激任务
        controller.stop_task(listen_duration=3)
        return 1
    finally:
        # 确保断开连接
        controller.disconnect()
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
