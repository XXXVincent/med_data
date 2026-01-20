/*
 * 任务控制版电刺激设备Arduino固件
 * 无锡市思知瑞科技有限公司
 * 淘宝店铺：大脑实验室
 * 店铺网址： http://brainlab.taobao.com 
 * 工作日联系电话：0510-66759621
 * 
 * 功能：
 * 1. 接收串口命令控制刺激任务的开启和关闭
 * 2. 命令格式：
 *    - START：开始执行刺激序列
 *    - STOP：停止执行刺激序列
 * 3. 刺激序列：
 *    - 开启通道1，关闭通道2，持续5秒
 *    - 关闭通道1，开启通道2，持续5秒
 *    - 关闭所有通道
 *    - 开启所有通道，持续5秒
 *    - 关闭所有通道
 * 4. 实时状态反馈
 */

#include <Wire.h>
#include <stdlib.h>

// 定义常量
#define BAUD_RATE 115200
#define SLAVE_ADDRESS 0x01

// 刺激数据包定义
unsigned char tx1_data[15] = {0xFA, 0x01, 0x61, 0x94, 0x00, 0x14, 0x61, 0x94, 0x00, 0x14, 0x01, 0x01, 0x1E, 0x1E, 0xAF};

// 刺激参数
unsigned char Val1_1 = 1;  // 通道1强度值（默认20）
unsigned char Val1_2 = 1;  // 通道2强度值（默认40）
unsigned char channel1_state = 1;  // 通道1状态：0关闭，1开启
unsigned char channel2_state = 1;  // 通道2状态：0关闭，1开启
unsigned int stimulation_duration = 5000;  // 刺激持续时间（毫秒，默认5秒）
unsigned int sequence_delay = 1000;  // 序列间延迟（毫秒，默认1秒）

// 控制标志
bool run_stimulation = false;  // 刺激任务运行标志：false停止，true运行

// 串口接收缓冲区 - 使用固定大小的char数组替代String
#define BUFFER_SIZE 32
char serial_buffer[BUFFER_SIZE];
int buffer_index = 0;
void setup() {
  Wire.begin();  
  Serial.begin(BAUD_RATE);
  Serial.println("电刺激设备固件已启动");
  Serial.println("支持命令：START, STOP, SET_INTENSITY, SET_CHANNELS, SET_DURATION, SET_DELAY, SET_VAL, STATUS");
  Serial.println("等待命令...");
  
  // 等待串口初始化完成
  delay(2000);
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

void check_serial_commands() {
  /*
   * 检查并处理串口命令
   */
  // 检查串口是否有数据
  if (Serial.available() > 0) {
    // 读取所有可用字节
    while (Serial.available() > 0) {
      char c = Serial.read();

      // 处理接收到的字符
      if (c == '\n' || c == '\r') {
        // 完整命令接收完毕，处理命令
      if (buffer_index > 0) {
        // 添加字符串结束符
        serial_buffer[buffer_index] = '\0';
        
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
}

// 辅助函数：去除字符串前后的空格
void trim_string(char* str) {
  // 去除前导空格
  char* start = str;
  while (*start && isspace(*start)) {
    start++;
  }
  
  // 去除尾随空格
  char* end = str + strlen(str) - 1;
  while (end > start && isspace(*end)) {
    end--;
  }
  
  // 设置新的字符串结束符
  *(end + 1) = '\0';
  
  // 如果有前导空格，将内容前移
  if (start > str) {
    memmove(str, start, strlen(start) + 1);
  }
}

// 辅助函数：将字符串转换为大写
void to_upper(char* str) {
  for (int i = 0; str[i]; i++) {
    str[i] = toupper(str[i]);
  }
}

// 辅助函数：检查字符串是否以特定前缀开头
bool starts_with(const char* str, const char* prefix) {
  return strncmp(str, prefix, strlen(prefix)) == 0;
}

// 辅助函数：解析命令中的两个数值参数
bool parse_two_params(const char* cmd, int* param1, int* param2) {
  // 查找第一个空格
  const char* space1 = strchr(cmd, ' ');
  if (!space1) return false;
  
  // 查找第二个空格
  const char* space2 = strchr(space1 + 1, ' ');
  if (!space2) return false;
  
  // 提取参数（使用临时缓冲区避免修改原始字符串）
  char param1_str[10];
  char param2_str[10];
  
  int len1 = space2 - space1 - 1;
  int len2 = strlen(space2 + 1);
  
  // 确保参数长度不超过缓冲区大小
  if (len1 >= sizeof(param1_str) || len2 >= sizeof(param2_str)) {
    return false;
  }
  
  // 复制参数到临时缓冲区
  strncpy(param1_str, space1 + 1, len1);
  param1_str[len1] = '\0';
  
  strncpy(param2_str, space2 + 1, len2);
  param2_str[len2] = '\0';
  
  // 转换为整数
  *param1 = atoi(param1_str);
  *param2 = atoi(param2_str);
  
  return true;
}

// 辅助函数：解析命令中的单个数值参数
bool parse_one_param(const char* cmd, int* param) {
  // 查找第一个空格
  const char* space = strchr(cmd, ' ');
  if (!space) return false;
  
  // 直接使用atoi转换
  *param = atoi(space + 1);
  return true;
}

void process_command(char* command) {
  /*
   * 处理接收到的命令
   */
  // 创建命令副本，避免修改原始缓冲区
  char cmd_copy[BUFFER_SIZE];
  strncpy(cmd_copy, command, BUFFER_SIZE);
  cmd_copy[BUFFER_SIZE - 1] = '\0';
  
  // 去除命令前后的空格和换行符
  trim_string(cmd_copy);
  
  // 转换为大写，方便比较
  to_upper(cmd_copy);
  
  // 解析命令和参数
  if (starts_with(cmd_copy, "START")) {
    // 开始执行刺激序列
    run_stimulation = true;
    Serial.println("已开始执行刺激序列");
  } 
  else if (starts_with(cmd_copy, "STOP")) {
    // 停止执行刺激序列
    run_stimulation = false;
    Serial.println("已停止执行刺激序列");
    
    // 确保所有通道关闭
    stop_all_channels();
  } 
  else if (starts_with(cmd_copy, "SET_INTENSITY") || starts_with(cmd_copy, "SET_VAL")) {
    // 设置强度值：SET_INTENSITY <ch1> <ch2> 或 SET_VAL <val1> <val2>
    int ch1_val, ch2_val;
    if (parse_two_params(cmd_copy, &ch1_val, &ch2_val)) {
      // 添加强度值范围限制，确保值在0-255范围内
      ch1_val = constrain(ch1_val, 0, 255);
      ch2_val = constrain(ch2_val, 0, 255);
      
      Val1_1 = (unsigned char)ch1_val;
      Val1_2 = (unsigned char)ch2_val;
      
      // 直接更新tx1_data数组中的强度字段，确保立即生效
      // 这是设备实际控制强度的位置
      tx1_data[12] = Val1_1;  // 通道1强度（8位，实际控制位置）
      tx1_data[13] = Val1_2;  // 通道2强度（8位，实际控制位置）
      
      // 如果当前正在运行刺激，不需要额外操作，因为execute_stimulation_sequence会使用最新值
      // 如果当前没有运行刺激，我们也已经更新了tx1_data数组，确保下次运行时使用最新值
      
      Serial.print("已设置强度值: 通道1=");
      Serial.print(ch1_val);
      Serial.print(", 通道2=");
      Serial.print(ch2_val);
      Serial.print(" | 实际写入tx1_data: 通道1强度(位置12)=");
      Serial.print(tx1_data[12]);
      Serial.print(", 通道2强度(位置13)=");
      Serial.println(tx1_data[13]);
    } else {
      Serial.println("命令格式错误: SET_INTENSITY <ch1> <ch2> 或 SET_VAL <val1> <val2>");
    }
  } 
  else if (starts_with(cmd_copy, "SET_CHANNELS")) {
    // 设置通道开关状态：SET_CHANNELS <ch1> <ch2>
    int ch1, ch2;
    if (parse_two_params(cmd_copy, &ch1, &ch2)) {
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
  else if (starts_with(cmd_copy, "SET_DURATION")) {
    // 设置刺激持续时间：SET_DURATION <ms>
    int duration;
    if (parse_one_param(cmd_copy, &duration)) {
      stimulation_duration = (unsigned int)duration;
      
      // 更新tx1_data数组中的持续时间字段
      // 假设第5-6字节和第9-10字节是持续时间字段（根据初始值0x00, 0x14=20毫秒）
      // 将持续时间转换为两个字节的十六进制值
      tx1_data[4] = (unsigned char)((duration >> 8) & 0xFF);  // 持续时间高字节
      tx1_data[5] = (unsigned char)(duration & 0xFF);        // 持续时间低字节
      tx1_data[8] = tx1_data[4];  // 通道2使用相同的持续时间
      tx1_data[9] = tx1_data[5];  // 通道2使用相同的持续时间
      
      Serial.print("已设置刺激持续时间: ");
      Serial.print(duration);
      Serial.println("毫秒");
    } else {
      Serial.println("命令格式错误: SET_DURATION <ms>");
    }
  } 
  else if (starts_with(cmd_copy, "SET_DELAY")) {
    // 设置序列间延迟：SET_DELAY <ms>
    int delay_val;
    if (parse_one_param(cmd_copy, &delay_val)) {
      sequence_delay = (unsigned int)delay_val;
      Serial.print("已设置序列间延迟: ");
      Serial.print(delay_val);
      Serial.println("毫秒");
    } else {
      Serial.println("命令格式错误: SET_DELAY <ms>");
    }
  } 
  else if (starts_with(cmd_copy, "STATUS")) {
    // 获取当前状态
    Serial.println("当前设备状态：");
    Serial.print("  运行状态: ");
    Serial.println(run_stimulation ? "运行中" : "已停止");
    Serial.print("  通道1状态: ");
    Serial.println(channel1_state ? "开启" : "关闭");
    Serial.print("  通道2状态: ");
    Serial.println(channel2_state ? "开启" : "关闭");
    Serial.print("  通道1强度: ");
    Serial.println(Val1_1);
    Serial.print("  通道2强度: ");
    Serial.println(Val1_2);
    Serial.print("  刺激持续时间: ");
    Serial.print(stimulation_duration);
    Serial.println("毫秒");
    Serial.print("  序列间延迟: ");
    Serial.print(sequence_delay);
    Serial.println("毫秒");
  } 
  else {
    // 未知命令
    Serial.print("未知命令: ");
    Serial.println(cmd_copy);
  }
}

void execute_stimulation_sequence() {
  /*
   * 执行刺激序列
   */
  // 使用当前设置的通道状态
  tx1_data[10] = channel1_state;
  tx1_data[11] = channel2_state;
  // 更新强度，保持位置3和7为固定值，只更新位置12和13
  // 位置3：通道1强度低字节（固定值0x94）
  tx1_data[3] = 0x94;
  // 位置7：通道2强度低字节（固定值0x94）
  tx1_data[7] = 0x94;
  // 位置12：通道1强度（8位）
  tx1_data[12] = Val1_1;
  // 位置13：通道2强度（8位）
  tx1_data[13] = Val1_2;
  
  // 发送刺激命令
  send_i2c_command();
  
  // 打印当前刺激状态
  Serial.print("M1_刺激执行: ");
  Serial.print("通道1=");
  Serial.print(channel1_state ? "开启" : "关闭");
  Serial.print(", 强度1=");
  Serial.print(Val1_1);
  Serial.print(", 通道2=");
  Serial.print(channel2_state ? "开启" : "关闭");
  Serial.print(", 强度2=");
  Serial.print(Val1_2);
  Serial.print(", 持续时间=");
  Serial.print(stimulation_duration);
  Serial.println("ms");
  
  // 等待设定的刺激持续时间，期间仍可接收STOP命令
  unsigned long start_time = millis();
  while (millis() - start_time < stimulation_duration) {
    if (!run_stimulation) return;  // 检查是否需要停止
    check_serial_commands();  // 检查串口命令
    delay(100);
  }
  
  // 关闭所有通道
  stop_all_channels();
  
  // 等待设定的序列间延迟，期间仍可接收STOP命令
  start_time = millis();
  while (millis() - start_time < sequence_delay) {
    if (!run_stimulation) return;  // 检查是否需要停止
    check_serial_commands();  // 检查串口命令
    delay(100);
  }
  
  // 再次开启通道，形成循环刺激
  tx1_data[10] = channel1_state;
  tx1_data[11] = channel2_state;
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
  
  Serial.print("M1_刺激执行: ");
  Serial.print("通道1=");
  Serial.print(channel1_state ? "开启" : "关闭");
  Serial.print(", 强度1=");
  Serial.print(Val1_1);
  Serial.print(", 通道2=");
  Serial.print(channel2_state ? "开启" : "关闭");
  Serial.print(", 强度2=");
  Serial.print(Val1_2);
  Serial.print(", 持续时间=");
  Serial.print(stimulation_duration);
  Serial.println("ms");
  
  // 等待设定的刺激持续时间，期间仍可接收STOP命令
  start_time = millis();
  while (millis() - start_time < stimulation_duration) {
    if (!run_stimulation) return;  // 检查是否需要停止
    check_serial_commands();  // 检查串口命令
    delay(100);
  }
  
  // 关闭所有通道
  stop_all_channels();
  
  // 等待设定的序列间延迟，期间仍可接收STOP命令
  start_time = millis();
  while (millis() - start_time < sequence_delay) {
    if (!run_stimulation) return;  // 检查是否需要停止
    check_serial_commands();  // 检查串口命令
    delay(100);
  }
}

void send_i2c_command() {
  /*
   * 发送I2C命令
   */
  // 发送前输出完整的tx1_data数组和强度信息
  Serial.print("[DEBUG] 发送I2C命令 - 完整数据包: ");
  for (int i = 0; i < 15; i++) {
    Serial.print(tx1_data[i], HEX);
    Serial.print(" ");
  }
  Serial.println();
  
  // 输出实际强度值
  Serial.print("[DEBUG] 发送I2C命令 - 实际强度值: ");
  Serial.print("通道1强度(位置12)= ");
  Serial.print(tx1_data[12], DEC);
  Serial.print(" (0x");
  Serial.print(tx1_data[12], HEX);
  Serial.print(") | 通道2强度(位置13)= ");
  Serial.print(tx1_data[13], DEC);
  Serial.print(" (0x");
  Serial.print(tx1_data[13], HEX);
  Serial.println(")");
  
  Wire.beginTransmission(SLAVE_ADDRESS);     // 向地址为0x01的从机传送数据
  Wire.write(tx1_data, 15);
  Wire.endTransmission();       // 结束传送
  
  Serial.println("[DEBUG] I2C命令发送完成");
}

void stop_all_channels() {
  /*
   * 停止所有通道
   */
  tx1_data[10] = 0;  // 通道1关闭
  tx1_data[11] = 0;  // 通道2关闭
  send_i2c_command();
  Serial.println("已关闭所有通道");
}
