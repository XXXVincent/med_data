/*
 * 最简化版电刺激开关控制固件
 * 无锡市思知瑞科技有限公司
 * 淘宝店铺：大脑实验室
 * 店铺网址：http://brainlab.taobao.com
 * 
 * 功能：
 * 1. 接收串口命令控制刺激开关
 * 2. 支持两个命令：START（启动刺激）和 STOP（关闭刺激）
 * 3. 使用固定的命令格式
 * 
 * 串口命令：
 * - START：启动刺激（开启所有通道）
 * - STOP：关闭刺激（关闭所有通道）
 */

#include <Wire.h>

// 定义常量
#define BAUD_RATE 115200
#define SLAVE_ADDRESS 0x01

// 固定命令格式
unsigned char tx1_data[15] = {0xFA, 0x01, 0x61, 0x94, 0x00, 0x14, 0x61, 0x94, 0x00, 0x14, 0x01, 0x01, 0x1E, 0x1E, 0xAF};

// 串口接收缓冲区
String serial_buffer = "";

void setup() {
  // 初始化I2C通信
  Wire.begin();
  
  // 初始化串口通信
  Serial.begin(BAUD_RATE);
  Serial.println("最简化版电刺激开关控制固件已启动");
  Serial.println("支持的命令：");
  Serial.println("  START - 启动刺激（开启所有通道）");
  Serial.println("  STOP  - 关闭刺激（关闭所有通道）");
  Serial.println("等待命令...");
  
  // 初始状态：关闭所有通道
  stop_stimulation();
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
}

void process_command(String command) {
  /*
   * 处理串口命令
   */
  command.trim();
  Serial.print("收到命令: ");
  Serial.println(command);
  
  // 转换为大写，方便比较
  command.toUpperCase();
  
  if (command.equals("START")) {
    // 启动刺激
    start_stimulation();
  } else if (command.equals("STOP")) {
    // 关闭刺激
    stop_stimulation();
  } else {
    // 未知命令
    Serial.println("未知命令");
    return;
  }
  
  // 发送当前状态
  send_status();
}

void start_stimulation() {
  /*
   * 启动刺激
   * 开启所有通道
   */
  // 设置通道状态为开启
  tx1_data[10] = 0x01; // 通道1开启
  tx1_data[11] = 0x01; // 通道2开启
  
  // 发送I2C命令
  send_i2c_command();
  
  Serial.println("已启动刺激");
}

void stop_stimulation() {
  /*
   * 关闭刺激
   * 关闭所有通道
   */
  // 设置通道状态为关闭
  tx1_data[10] = 0x00; // 通道1关闭
  tx1_data[11] = 0x00; // 通道2关闭
  
  // 发送I2C命令
  send_i2c_command();
  
  Serial.println("已关闭刺激");
}

void send_i2c_command() {
  /*
   * 发送I2C命令
   */
  Serial.print("发送I2C命令: ");
  for (int i = 0; i < 15; i++) {
    Serial.print(tx1_data[i], HEX);
    Serial.print(" ");
  }
  Serial.println();
  
  // 发送I2C命令
  Wire.beginTransmission(SLAVE_ADDRESS);
  Wire.write(tx1_data, 15);
  byte result = Wire.endTransmission();
  
  // 显示结果
  Serial.print("I2C发送结果: ");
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
  Serial.print("当前状态: ");
  if (tx1_data[10] == 0x01 || tx1_data[11] == 0x01) {
    Serial.print("刺激开启 - ");
    Serial.print("通道1: ");
    Serial.print(tx1_data[10] ? "开启" : "关闭");
    Serial.print(", 通道2: ");
    Serial.print(tx1_data[11] ? "开启" : "关闭");
  } else {
    Serial.print("刺激关闭");
  }
  Serial.println();
}
