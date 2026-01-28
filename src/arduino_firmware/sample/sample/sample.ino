/*
 * 无锡市思知瑞科技有限公司
 * 淘宝店铺：大脑实验室
 * 店铺网址： http://brainlab.taobao.com 
 * 工作日联系电话：0510-66759621
 * 
 * 实时控制版电刺激设备Arduino固件
 * 功能：
 * 1. 支持通过串口指令实时控制刺激通道
 * 2. 支持通道1和通道2的独立开关控制
 * 3. 支持通道强度调节
 * 4. 支持实时状态反馈
 * 
 * 串口指令格式：
 * - CH1_ON: 开启通道1
 * - CH1_OFF: 关闭通道1
 * - CH2_ON: 开启通道2
 * - CH2_OFF: 关闭通道2
 * - ALL_ON: 开启所有通道
 * - ALL_OFF: 关闭所有通道
 * - INT1:XX: 设置通道1强度为XX（0-255）
 * - INT2:XX: 设置通道2强度为XX（0-255）
 * - STATUS: 查询当前状态
 */

#include <Wire.h>

// 定义常量
#define BAUD_RATE 115200
#define SLAVE_ADDRESS 0x01

// 刺激数据包定义
unsigned char tx1_data[15] = {0xFA, 0x01, 0x61, 0x94, 0x00, 0x14, 0x61, 0x94, 0x00, 0x14, 0x00, 0x00, 0x1E, 0x1E, 0xAF};

// 刺激参数
unsigned char ch1_state = 0;    // 通道1状态：0关闭，1开启
unsigned char ch2_state = 0;    // 通道2状态：0关闭，1开启
unsigned char ch1_intensity = 20; // 通道1强度：0-255
unsigned char ch2_intensity = 40; // 通道2强度：0-255

// 串口接收缓冲区
String serial_buffer = "";

void setup() {
  // 初始化I2C通信
  Wire.begin();
  
  // 初始化串口通信
  Serial.begin(BAUD_RATE);
  Serial.println("实时控制版电刺激设备固件已启动");
  Serial.println("支持的串口指令：");
  Serial.println("  CH1_ON   - 开启通道1");
  Serial.println("  CH1_OFF  - 关闭通道1");
  Serial.println("  CH2_ON   - 开启通道2");
  Serial.println("  CH2_OFF  - 关闭通道2");
  Serial.println("  ALL_ON   - 开启所有通道");
  Serial.println("  ALL_OFF  - 关闭所有通道");
  Serial.println("  INT1:XX  - 设置通道1强度为XX（0-255）");
  Serial.println("  INT2:XX  - 设置通道2强度为XX（0-255）");
  Serial.println("  STATUS   - 查询当前状态");
  Serial.println("等待命令...");
  
  // 初始状态：关闭所有通道
  update_stimulation();
}

void loop() {
  // 检查串口是否有数据
  if (Serial.available() > 0) {
    char c = Serial.read();
    
    // 处理接收到的字符
    if (c == '\n' || c == '\r') {
      // 完整命令接收完毕，处理命令
      if (serial_buffer.length() > 0) {
        process_serial_command(serial_buffer);
        serial_buffer = "";
      }
    } else {
      // 继续接收字符
      serial_buffer += c;
    }
  }
}

void process_serial_command(String command) {
  /*
   * 处理串口命令
   */
  command.trim();
  Serial.print("收到命令: ");
  Serial.println(command);
  
  // 转换为大写，方便比较
  command.toUpperCase();
  
  // 解析命令
  if (command.equals("CH1_ON")) {
    // 开启通道1
    ch1_state = 1;
    Serial.println("执行: 开启通道1");
  } 
  else if (command.equals("CH1_OFF")) {
    // 关闭通道1
    ch1_state = 0;
    Serial.println("执行: 关闭通道1");
  } 
  else if (command.equals("CH2_ON")) {
    // 开启通道2
    ch2_state = 1;
    Serial.println("执行: 开启通道2");
  } 
  else if (command.equals("CH2_OFF")) {
    // 关闭通道2
    ch2_state = 0;
    Serial.println("执行: 关闭通道2");
  } 
  else if (command.equals("ALL_ON")) {
    // 开启所有通道
    ch1_state = 1;
    ch2_state = 1;
    Serial.println("执行: 开启所有通道");
  } 
  else if (command.equals("ALL_OFF")) {
    // 关闭所有通道
    ch1_state = 0;
    ch2_state = 0;
    Serial.println("执行: 关闭所有通道");
  } 
  else if (command.startsWith("INT1:")) {
    // 设置通道1强度
    String value_str = command.substring(5);
    int value = value_str.toInt();
    // 限制强度范围0-255
    ch1_intensity = constrain(value, 0, 255);
    Serial.print("执行: 设置通道1强度为 ");
    Serial.println(ch1_intensity);
  } 
  else if (command.startsWith("INT2:")) {
    // 设置通道2强度
    String value_str = command.substring(5);
    int value = value_str.toInt();
    // 限制强度范围0-255
    ch2_intensity = constrain(value, 0, 255);
    Serial.print("执行: 设置通道2强度为 ");
    Serial.println(ch2_intensity);
  } 
  else if (command.equals("STATUS")) {
    // 查询当前状态
    send_status();
    return; // 不需要更新刺激
  } 
  else {
    // 未知命令
    Serial.print("未知命令: ");
    Serial.println(command);
    return; // 不需要更新刺激
  }
  
  // 更新刺激输出
  update_stimulation();
  
  // 发送当前状态
  send_status();
}

void update_stimulation() {
  /*
   * 更新刺激输出
   * 将当前状态写入tx1_data数组，并发送I2C命令
   */
  // 更新状态
  tx1_data[10] = ch1_state;
  tx1_data[11] = ch2_state;
  
  // 更新强度，保持位置3和7为固定值，只更新位置12和13
  // 位置3：通道1强度低字节（固定值0x94）
  tx1_data[3] = 0x94;
  // 位置7：通道2强度低字节（固定值0x94）
  tx1_data[7] = 0x94;
  // 位置12：通道1强度（8位）
  tx1_data[12] = ch1_intensity;
  // 位置13：通道2强度（8位）
  tx1_data[13] = ch2_intensity;
  
  // 发送I2C命令
  Serial.print("[DEBUG] 发送I2C命令: ");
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
  byte result = Wire.endTransmission();       // 结束传送
  
  // 显示I2C发送结果
  Serial.print("[DEBUG] I2C发送结果: ");
  switch (result) {
    case 0: Serial.println("成功"); break;
    case 1: Serial.println("数据溢出"); break;
    case 2: Serial.println("NACK 地址"); break;
    case 3: Serial.println("NACK 数据"); break;
    case 4: Serial.println("其他错误"); break;
    default: Serial.println("未知错误"); break;
  }
}

void send_status() {
  /*
   * 发送当前状态
   */
  Serial.print("<STATUS,CH1:");
  Serial.print(ch1_state ? "ON" : "OFF");
  Serial.print(",INT1:");
  Serial.print(ch1_intensity);
  Serial.print(",CH2:");
  Serial.print(ch2_state ? "ON" : "OFF");
  Serial.print(",INT2:");
  Serial.println(ch2_intensity);
}
