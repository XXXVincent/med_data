/*
 * 简化版任务控制电刺激设备Arduino固件
 * 无锡市思知瑞科技有限公司
 * 淘宝店铺：大脑实验室
 * 
 * 功能：
 * 1. 接收串口命令控制刺激任务的开启和关闭
 * 2. 支持设置强度、通道状态
 * 3. 执行简化的刺激序列
 * 4. 发送I2C命令控制设备
 * 5. 减少内存使用，避免内存不稳定问题
 * 
 * 命令格式：
 * - START：开始执行刺激序列
 * - STOP：停止执行刺激序列
 * - SET_INTENSITY <ch1> <ch2>：设置通道1和通道2强度
 * - SET_CHANNELS <ch1> <ch2>：设置通道1和通道2状态
 * - STATUS：查询当前状态
 */

#include <Wire.h>

// 定义常量
#define BAUD_RATE 115200
#define SLAVE_ADDRESS 0x01
#define BUFFER_SIZE 32

// 刺激数据包定义（固定15字节）
unsigned char tx1_data[15] = {0xFA, 0x01, 0x61, 0x94, 0x00, 0x14, 0x61, 0x94, 0x00, 0x14, 0x00, 0x00, 0x14, 0x28, 0xAF};

// 刺激参数（使用全局变量，减少栈内存使用）
unsigned char Val1_1 = 20;  // 通道1强度：0-255
unsigned char Val1_2 = 40;  // 通道2强度：0-255
unsigned char channel1_state = 1;  // 通道1状态：0关闭，1开启
unsigned char channel2_state = 1;  // 通道2状态：0关闭，1开启
unsigned int stimulation_duration = 5000;  // 刺激持续时间（毫秒，默认5秒）
unsigned int sequence_delay = 1000;  // 序列间延迟（毫秒，默认1秒）

// 控制标志
bool run_stimulation = false;  // 刺激任务运行标志：false停止，true运行

// 串口接收缓冲区（使用固定大小数组，避免String类导致的内存碎片化）
char serial_buffer[BUFFER_SIZE];
int buffer_index = 0;

// 简化的字符串比较函数，避免使用String类
bool starts_with(const char* str, const char* prefix) {
  while (*prefix) {
    if (*str++ != *prefix++) {
      return false;
    }
  }
  return true;
}

// 简化的参数解析函数，提取两个整数参数
bool parse_two_params(const char* cmd, int* param1, int* param2) {
  // 跳过命令部分，找到第一个空格
  while (*cmd && *cmd != ' ') cmd++;
  if (!*cmd) return false;
  cmd++; // 跳过空格
  
  // 解析第一个参数
  *param1 = 0;
  while (*cmd && *cmd != ' ') {
    if (*cmd >= '0' && *cmd <= '9') {
      *param1 = *param1 * 10 + (*cmd - '0');
    } else {
      return false;
    }
    cmd++;
  }
  
  // 找到第二个空格
  while (*cmd && *cmd == ' ') cmd++;
  if (!*cmd) return false;
  
  // 解析第二个参数
  *param2 = 0;
  while (*cmd && *cmd != ' ') {
    if (*cmd >= '0' && *cmd <= '9') {
      *param2 = *param2 * 10 + (*cmd - '0');
    } else {
      return false;
    }
    cmd++;
  }
  
  return true;
}

// 发送I2C命令
void send_i2c_command() {
  Wire.beginTransmission(SLAVE_ADDRESS);
  Wire.write(tx1_data, 15);
  Wire.endTransmission();
}

// 停止所有通道
void stop_all_channels() {
  tx1_data[10] = 0;  // 通道1关闭
  tx1_data[11] = 0;  // 通道2关闭
  send_i2c_command();
}

// 执行简化的刺激序列
void execute_stimulation_sequence() {
  // 阶段1：开启通道1，关闭通道2
  tx1_data[10] = 1;  // 通道1开启
  tx1_data[11] = 0;  // 通道2关闭
  // 更新强度，保持位置3和7为固定值，只更新位置12和13
  // 位置3：通道1强度低字节（固定值0x94）
  tx1_data[3] = 0x94;
  // 位置7：通道2强度低字节（固定值0x94）
  tx1_data[7] = 0x94;
  // 位置12：通道1强度（8位）
  tx1_data[12] = Val1_1;
  // 位置13：通道2强度（8位）
  tx1_data[13] = Val1_2;
  send_i2c_command();
  
  // 等待刺激持续时间
  unsigned long start_time = millis();
  while (millis() - start_time < stimulation_duration) {
    if (!run_stimulation) {
      stop_all_channels();
      return;
    }
    delay(100);  // 减少CPU占用
  }
  
  // 阶段2：关闭通道1，开启通道2
  tx1_data[10] = 0;  // 通道1关闭
  tx1_data[11] = 1;  // 通道2开启
  // 更新所有控制强度的位置
  tx1_data[3] = Val1_1;    // 位置3：通道1强度低字节
  tx1_data[7] = Val1_2;    // 位置7：通道2强度低字节
  tx1_data[12] = Val1_1;   // 位置12：通道1强度（8位）
  tx1_data[13] = Val1_2;   // 位置13：通道2强度（8位）
  send_i2c_command();
  
  // 等待刺激持续时间
  start_time = millis();
  while (millis() - start_time < stimulation_duration) {
    if (!run_stimulation) {
      stop_all_channels();
      return;
    }
    delay(100);  // 减少CPU占用
  }
  
  // 阶段3：关闭所有通道
  stop_all_channels();
  
  // 等待序列间延迟
  start_time = millis();
  while (millis() - start_time < sequence_delay) {
    if (!run_stimulation) {
      stop_all_channels();
      return;
    }
    delay(100);  // 减少CPU占用
  }
  
  // 阶段4：开启所有通道
  tx1_data[10] = 1;  // 通道1开启
  tx1_data[11] = 1;  // 通道2开启
  // 更新所有控制强度的位置
  tx1_data[3] = Val1_1;    // 位置3：通道1强度低字节
  tx1_data[7] = Val1_2;    // 位置7：通道2强度低字节
  tx1_data[12] = Val1_1;   // 位置12：通道1强度（8位）
  tx1_data[13] = Val1_2;   // 位置13：通道2强度（8位）
  send_i2c_command();
  
  // 等待刺激持续时间
  start_time = millis();
  while (millis() - start_time < stimulation_duration) {
    if (!run_stimulation) {
      stop_all_channels();
      return;
    }
    delay(100);  // 减少CPU占用
  }
  
  // 阶段5：关闭所有通道
  stop_all_channels();
  
  // 等待序列间延迟
  start_time = millis();
  while (millis() - start_time < sequence_delay) {
    if (!run_stimulation) {
      stop_all_channels();
      return;
    }
    delay(100);  // 减少CPU占用
  }
}

// 处理串口命令
void process_command(char* cmd) {
  // 简化命令处理，只保留核心功能
  if (starts_with(cmd, "START")) {
    // 开始执行刺激序列
    run_stimulation = true;
    Serial.println("已开始刺激序列");
  }
  else if (starts_with(cmd, "STOP")) {
    // 停止执行刺激序列
    run_stimulation = false;
    stop_all_channels();
    Serial.println("已停止刺激序列");
  }
  else if (starts_with(cmd, "SET_INTENSITY")) {
    // 设置强度值：SET_INTENSITY <ch1> <ch2>
    int ch1_val, ch2_val;
    if (parse_two_params(cmd, &ch1_val, &ch2_val)) {
      // 添加强度值范围限制
      ch1_val = constrain(ch1_val, 0, 255);
      ch2_val = constrain(ch2_val, 0, 255);
      
      // 更新强度值并立即写入tx1_data数组
      Val1_1 = (unsigned char)ch1_val;
      Val1_2 = (unsigned char)ch2_val;
      
      // 立即更新tx1_data数组，确保强度值立即生效
      tx1_data[12] = Val1_1;
      tx1_data[13] = Val1_2;
      
      Serial.print("已设置强度: 通道1=");
      Serial.print(ch1_val);
      Serial.print(", 通道2=");
      Serial.println(ch2_val);
    } else {
      Serial.println("命令格式错误: SET_INTENSITY <ch1> <ch2>");
    }
  }
  else if (starts_with(cmd, "SET_CHANNELS")) {
    // 设置通道开关状态：SET_CHANNELS <ch1> <ch2>
    int ch1, ch2;
    if (parse_two_params(cmd, &ch1, &ch2)) {
      channel1_state = (ch1 == 0) ? 0 : 1;
      channel2_state = (ch2 == 0) ? 0 : 1;
      
      Serial.print("已设置通道状态: 通道1=");
      Serial.print(channel1_state ? "开启" : "关闭");
      Serial.print(", 通道2=");
      Serial.println(channel2_state ? "开启" : "关闭");
    } else {
      Serial.println("命令格式错误: SET_CHANNELS <ch1> <ch2> (0=关闭, 1=开启)");
    }
  }
  else if (starts_with(cmd, "STATUS")) {
    // 查询当前状态
    Serial.print("当前状态: ");
    Serial.print("run_stimulation=");
    Serial.print(run_stimulation ? "true" : "false");
    Serial.print(", 通道1状态=");
    Serial.print(channel1_state ? "开启" : "关闭");
    Serial.print(", 通道2状态=");
    Serial.print(channel2_state ? "开启" : "关闭");
    Serial.print(", 通道1强度=");
    Serial.print(Val1_1);
    Serial.print(", 通道2强度=");
    Serial.println(Val1_2);
  }
  else {
    // 未知命令
    Serial.print("未知命令: ");
    Serial.println(cmd);
  }
}

// 检查并处理串口命令
void check_serial_commands() {
  // 检查串口是否有数据
  if (Serial.available() > 0) {
    char c = Serial.read();
    
    // 处理接收到的字符
    if (c == '\n' || c == '\r') {
      // 完整命令接收完毕，处理命令
      if (buffer_index > 0) {
        // 添加字符串结束符
        serial_buffer[buffer_index] = '\0';
        
        // 处理命令
        process_command(serial_buffer);
        
        // 重置缓冲区
        buffer_index = 0;
      }
    } else {
      // 继续接收字符，确保不超出缓冲区大小
      if (buffer_index < BUFFER_SIZE - 1) {
        serial_buffer[buffer_index++] = c;
      }
    }
  }
}

void setup() {
  // 初始化I2C通信
  Wire.begin();
  
  // 初始化串口通信
  Serial.begin(BAUD_RATE);
  
  // 简化的启动信息
  Serial.println("简化版任务控制电刺激设备固件已启动");
  Serial.println("支持命令：START, STOP, SET_INTENSITY, SET_CHANNELS, STATUS");
  
  // 等待串口初始化完成
  delay(1000);
}

void loop() {
  // 检查并处理串口命令
  check_serial_commands();
  
  // 只有当run_stimulation为true时，才执行刺激序列
  if (run_stimulation) {
    execute_stimulation_sequence();
  } else {
    // 不执行刺激时，短暂延迟，减少CPU占用
    delay(50);
  }
}
