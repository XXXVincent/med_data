/*
 * 简单版电刺激设备Arduino固件
 * 用于实现最基本的刺激功能
 * 
 * 固件功能：
 * 1. 接收串口命令控制刺激通道
 * 2. 支持通道1和通道2的开启/关闭
 * 3. 支持通道强度调节
 * 4. 简单的命令格式：CH1:STATE:INTENSITY,CH2:STATE:INTENSITY
 *    例如：CH1:1:30,CH2:0:0 - 开启通道1，强度30；关闭通道2
 * 5. 实时反馈当前状态
 */

// 定义常量
#define BAUD_RATE 115200

// 刺激参数默认值
int ch1_state = 0;    // 通道1状态：0关闭，1开启
int ch2_state = 0;    // 通道2状态：0关闭，1开启
int ch1_intensity = 0; // 通道1强度：0-255
int ch2_intensity = 0; // 通道2强度：0-255

// 串口接收缓冲区
String serial_buffer = "";

void setup() {
  // 初始化串口通信
  Serial.begin(BAUD_RATE);
  Serial.println("简单版电刺激设备固件已启动");
  Serial.println("命令格式：CH1:STATE:INTENSITY,CH2:STATE:INTENSITY");
  Serial.println("例如：CH1:1:30,CH2:0:0");
  Serial.println("等待命令...");
}

void loop() {
  // 检查串口是否有数据
  if (Serial.available() > 0) {
    char c = Serial.read();
    
    // 处理接收到的字符
    if (c == '\n' || c == '\r') {
      // 完整命令接收完毕，处理命令
      if (serial_buffer.length() > 0) {
        process_command(serial_buffer);
        serial_buffer = "";
      }
    } else {
      // 继续接收字符
      serial_buffer += c;
    }
  }
  
  // 每秒发送一次状态
  static unsigned long last_status_time = 0;
  if (millis() - last_status_time >= 1000) {
    send_status();
    last_status_time = millis();
  }
}

void process_command(String command) {
  /*
   * 处理接收到的命令
   * 命令格式：CH1:STATE:INTENSITY,CH2:STATE:INTENSITY
   */
  Serial.print("收到命令：");
  Serial.println(command);
  
  // 分割命令为通道部分
  int comma_pos = command.indexOf(',');
  if (comma_pos > 0) {
    String ch1_part = command.substring(0, comma_pos);
    String ch2_part = command.substring(comma_pos + 1);
    
    // 处理通道1命令
    parse_channel_command(ch1_part, 1);
    // 处理通道2命令
    parse_channel_command(ch2_part, 2);
  } else {
    // 只有一个通道命令，尝试解析
    parse_channel_command(command, 1);
  }
  
  // 执行刺激控制
  control_stimulation();
  
  // 发送响应
  send_response();
}

void parse_channel_command(String command_part, int channel) {
  /*
   * 解析单个通道命令
   * 格式：CHx:STATE:INTENSITY
   */
  // 检查命令前缀
  if (command_part.startsWith("CH1") || command_part.startsWith("CH2")) {
    // 分割状态和强度
    int first_colon = command_part.indexOf(':');
    int second_colon = command_part.indexOf(':', first_colon + 1);
    
    if (first_colon > 0 && second_colon > first_colon) {
      // 提取状态和强度
      String state_str = command_part.substring(first_colon + 1, second_colon);
      String intensity_str = command_part.substring(second_colon + 1);
      
      int state = state_str.toInt();
      int intensity = intensity_str.toInt();
      
      // 验证参数范围
      state = constrain(state, 0, 1);
      intensity = constrain(intensity, 0, 255);
      
      // 更新参数
      if (channel == 1) {
        ch1_state = state;
        ch1_intensity = intensity;
      } else if (channel == 2) {
        ch2_state = state;
        ch2_intensity = intensity;
      }
    }
  }
}

void control_stimulation() {
  /*
   * 控制刺激输出
   * 这里可以根据实际硬件连接修改
   * 当前只是模拟实现，实际应用中需要连接到具体的刺激电路
   */
  
  // 模拟刺激控制逻辑
  // 实际应用中，这里应该根据ch1_state、ch2_state、ch1_intensity、ch2_intensity
  // 控制对应的硬件输出
  
  Serial.print("[DEBUG] 控制刺激输出：");
  Serial.print("通道1: ");
  Serial.print(ch1_state ? "开启" : "关闭");
  Serial.print(", 强度: ");
  Serial.print(ch1_intensity);
  Serial.print(" | 通道2: ");
  Serial.print(ch2_state ? "开启" : "关闭");
  Serial.print(", 强度: ");
  Serial.println(ch2_intensity);
  
  // 示例：如果使用PWM输出控制强度
  // analogWrite(CH1_PIN, ch1_state ? ch1_intensity : 0);
  // analogWrite(CH2_PIN, ch2_state ? ch2_intensity : 0);
}

void send_status() {
  /*
   * 发送当前状态
   */
  Serial.print("<STATUS,CH1:");
  Serial.print(ch1_state);
  Serial.print(":");
  Serial.print(ch1_intensity);
  Serial.print(",CH2:");
  Serial.print(ch2_state);
  Serial.print(":");
  Serial.print(ch2_intensity);
  Serial.println(">");
}

void send_response() {
  /*
   * 发送命令响应
   */
  Serial.print("<RESPONSE,OK,CH1:");
  Serial.print(ch1_state);
  Serial.print(":");
  Serial.print(ch1_intensity);
  Serial.print(",CH2:");
  Serial.print(ch2_state);
  Serial.print(":");
  Serial.print(ch2_intensity);
  Serial.println(">");
}