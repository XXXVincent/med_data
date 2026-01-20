#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试强度设置后启动刺激任务，验证强度值是否保持
在同一个连接会话中完成所有操作，避免Arduino重启导致参数丢失
"""

import sys
import os
import time

# 添加src目录到路径
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from task_control import StimulationTaskController
import logging

# 设置日志级别为DEBUG，便于调试
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger('test_intensity_stimulation')

def main():
    """
    主函数，测试强度设置后启动刺激任务
    """
    # 创建控制器实例，指定正确的端口
    controller = StimulationTaskController(port='COM4')
    
    try:
        # 连接设备
        if controller.connect():
            logger.info("="*60)
            logger.info("设备连接成功，开始测试强度设置后启动刺激任务")
            
            # 1. 设置强度值
            ch1 = 30
            ch2 = 1
            logger.info(f"1. 设置强度值：通道1={ch1}, 通道2={ch2}")
            if controller.set_intensity(ch1, ch2, listen_duration=3):
                logger.info("强度设置命令发送成功")
            
            # 2. 获取当前状态，验证强度设置是否生效
            logger.info("\n2. 获取当前状态，验证强度设置是否生效")
            if controller.get_status(listen_duration=5):
                logger.info("状态获取命令发送成功")
            
            # 3. 启动刺激任务，查看刺激执行时的强度值
            logger.info("\n3. 启动刺激任务，查看刺激执行时的强度值")
            # 只监听5秒，避免长时间运行
            if controller.start_task(listen_duration=5):
                logger.info("刺激任务启动命令发送成功")
            
            # 4. 停止刺激任务
            logger.info("\n4. 停止刺激任务")
            if controller.stop_task(listen_duration=3):
                logger.info("刺激任务停止命令发送成功")
            
            # 5. 再次获取当前状态，验证强度值是否保持
            logger.info("\n5. 获取当前状态，验证强度值是否保持")
            if controller.get_status(listen_duration=5):
                logger.info("状态获取命令发送成功")
            
            logger.info("\n" + "="*60)
            logger.info("强度设置后启动刺激任务测试完成")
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
