#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试强度设置功能的脚本
在同一个连接会话中完成所有操作，避免Arduino重启导致参数丢失
"""

import sys
import os

# 添加src目录到路径
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from task_control import StimulationTaskController
import logging

# 设置日志级别为DEBUG，便于调试
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger('test_intensity_setting')

def main():
    """
    主函数，测试强度设置功能
    """
    # 创建控制器实例，指定正确的端口
    controller = StimulationTaskController(port='COM4')
    
    try:
        # 连接设备
        if controller.connect():
            logger.info("="*60)
            logger.info("设备连接成功，开始测试强度设置功能")
            
            # 1. 设置强度值
            ch1 = 30
            ch2 = 1
            logger.info(f"1. 设置强度值：通道1={ch1}, 通道2={ch2}")
            if controller.set_intensity(ch1, ch2):
                logger.info("强度设置命令发送成功")
            
            # 2. 获取当前状态，验证强度设置是否生效
            logger.info("\n2. 获取当前状态，验证强度设置是否生效")
            if controller.get_status(listen_duration=5):
                logger.info("状态获取命令发送成功")
            
            # 3. 再次设置不同的强度值
            ch1 = 50
            ch2 = 10
            logger.info(f"\n3. 设置新的强度值：通道1={ch1}, 通道2={ch2}")
            if controller.set_val(ch1, ch2):
                logger.info("强度设置命令发送成功")
            
            # 4. 再次获取当前状态，验证新的强度设置是否生效
            logger.info("\n4. 获取当前状态，验证新的强度设置是否生效")
            if controller.get_status(listen_duration=5):
                logger.info("状态获取命令发送成功")
            
            logger.info("\n" + "="*60)
            logger.info("强度设置测试完成")
            logger.info("="*60)
        else:
            logger.error("设备连接失败，无法进行测试")
            return 1
            
    except KeyboardInterrupt:
        logger.info("测试被用户中断")
    except Exception as e:
        logger.error(f"测试过程中发生错误: {str(e)}")
        return 1
    finally:
        # 确保断开连接
        controller.disconnect()
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
