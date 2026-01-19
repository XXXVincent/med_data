import numpy as np
import os
from src.data_preprocessor import EEGDataPreprocessor

# 创建测试目录
test_dir = "./test_edf"
if not os.path.exists(test_dir):
    os.makedirs(test_dir)

# 创建数据预处理器实例
preprocessor = EEGDataPreprocessor(sample_rate=250)
preprocessor.set_channels(["EEG1"])

# 生成模拟EEG数据 - 包含大数值（模拟TGAM原始数据）
# 使用类似TGAM的大数值范围
num_samples = 250  # 1秒数据
# 生成包含大数值的模拟数据，类似于错误信息中的-267701000
# 我们将生成一个包含大数值的数组来测试缩放功能
simulated_data = np.random.randint(-300000000, 300000000, size=(num_samples, 1), dtype=np.int32)
# 添加一些类似错误信息中的极端值
simulated_data[50] = -267701000  # 模拟错误信息中的极端值
simulated_data[150] = 267701000

print(f"生成的模拟数据范围: {np.min(simulated_data)} 到 {np.max(simulated_data)}")

# 测试EDF保存
try:
    edf_file = os.path.join(test_dir, "test_eeg.edf")
    preprocessor.save_as_eeg_format(simulated_data, edf_file)
    print(f"✓ EDF文件保存成功: {edf_file}")
    print("✓ EDF保存修复有效！")
except Exception as e:
    print(f"✗ EDF文件保存失败: {str(e)}")
    print("✗ EDF保存修复无效！")

# 清理测试文件
if os.path.exists(edf_file):
    os.remove(edf_file)
    print(f"测试文件已清理: {edf_file}")
os.rmdir(test_dir)
print("测试完成！")
