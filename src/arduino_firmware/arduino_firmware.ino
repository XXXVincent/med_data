/*
 * 电刺激设备Arduino固件
 * 无锡市思知瑞科技有限公司
 * 淘宝店铺：大脑实验室
 * 店铺网址：http://brainlab.taobao.com
 * 
 * 此固件用于控制电刺激设备，接收来自Python端的串口命令
 * 支持控制通道1和通道2的开启/关闭、强度、频率和波形
 */

// 包含必要的头文件
#include <Wire.h>

// 定义常量
#define BAUD_RATE 115200

// 定义命令格式
#define CMD_START 0xFA
#define CMD_END 0xAF
#define CMD_LENGTH 15

// 定义命令字节位置
#define CH1_STATE_BYTE 10
#define CH2_STATE_BYTE 11
#define CH1_INTENSITY_BYTE 12  // 通道1强度（位置12，8位）
#define CH2_INTENSITY_BYTE 13  // 通道2强度（位置13，8位）

// 初始化变量
unsigned char rx_data[CMD_LENGTH];
unsigned char rx_index = 0;
bool command_received = false;

void setup() {
  // 初始化串口通信
  Serial.begin(BAUD_RATE);
  while (!Serial) {
    ; // 等待串口连接
  }
  
  // 初始化I2C通信（如果设备使用I2C控制）
  Wire.begin();
  
  Serial.println("电刺激设备固件已启动");
  Serial.println("等待命令...");
}

void loop() {
  // 检查串口是否有数据
  if (Serial.available() > 0) {
    unsigned char byte = Serial.read();
    
    // 处理接收到的字节
    if (rx_index == 0 && byte != CMD_START) {
      // 寻找命令起始字节
      return;
    }
    
    // 存储接收到的字节
    rx_data[rx_index++] = byte;
    
    // 检查是否接收完整个命令
    if (rx_index == CMD_LENGTH) {
      // 检查命令结束字节
      if (rx_data[CMD_LENGTH - 1] == CMD_END) {
        // 命令接收完整，处理命令
        process_command();
      }
      
      // 重置接收缓冲区
      rx_index = 0;
    }
  }
  
  // 定期发送刺激状态信息（每500ms）
  static unsigned long last_send_time = 0;
  if (millis() - last_send_time >= 500) {
    send_stimulation_status();
    last_send_time = millis();
  }
}

void process_command() {
  /*
  处理接收到的命令
  */
  Serial.println("收到命令，开始处理...");
  
  // 输出接收到的命令（用于调试）
  Serial.print("命令: ");
  for (int i = 0; i < CMD_LENGTH; i++) {
    Serial.print(rx_data[i], HEX);
    Serial.print(" ");
  }
  Serial.println();
  
  // 从命令中提取参数
  bool ch1_state = (rx_data[CH1_STATE_BYTE] == 0x01);
  bool ch2_state = (rx_data[CH2_STATE_BYTE] == 0x01);
  unsigned char ch1_intensity = rx_data[CH1_INTENSITY_BYTE];
  unsigned char ch2_intensity = rx_data[CH2_INTENSITY_BYTE];
  
  // 输出提取的参数
  Serial.print("通道1状态: ");
  Serial.println(ch1_state ? "开启" : "关闭");
  Serial.print("通道2状态: ");
  Serial.println(ch2_state ? "开启" : "关闭");
  Serial.print("通道1强度: ");
  Serial.println(ch1_intensity);
  Serial.print("通道2强度: ");
  Serial.println(ch2_intensity);
  
  // 通过I2C发送命令到从设备
  Serial.print("[DEBUG] I2C发送开始 - 从机地址: 0x01, 数据长度: ");
  Serial.print(CMD_LENGTH);
  Serial.println("字节");
  
  Serial.print("[DEBUG] I2C发送数据: ");
  for (int i = 0; i < CMD_LENGTH; i++) {
    Serial.print(rx_data[i], HEX);
    Serial.print(" ");
  }
  Serial.println();
  
  Wire.beginTransmission(0x01); // 向地址为0x01的从机传送数据
  Serial.print("[DEBUG] I2C beginTransmission 调用");
  Serial.println();
  
  size_t bytes_written = Wire.write(rx_data, CMD_LENGTH);
  Serial.print("[DEBUG] I2C write 调用 - 实际写入字节数: ");
  Serial.println(bytes_written);
  
  byte result = Wire.endTransmission();
  Serial.print("[DEBUG] I2C endTransmission 调用 - 结果: ");
  
  // 解析endTransmission结果
  switch (result) {
    case 0: Serial.println("成功"); break;
    case 1: Serial.println("数据溢出"); break;
    case 2: Serial.println("NACK 地址"); break;
    case 3: Serial.println("NACK 数据"); break;
    case 4: Serial.println("其他错误"); break;
    default: Serial.println("未知错误"); break;
  }
  
  Serial.println("命令处理完成");
}

void send_stimulation_status() {
  /*
  定期发送刺激设备的状态信息
  格式：<STATUS,CH1_STATE,CH2_STATE,CH1_INTENSITY,CH2_INTENSITY,FREQUENCY,WAVEFORM\r\n>
  */
  
  // 从接收到的命令中提取当前状态（实际应用中应从设备读取真实状态）
  bool ch1_state = (rx_data[CH1_STATE_BYTE] == 0x01);
  bool ch2_state = (rx_data[CH2_STATE_BYTE] == 0x01);
  unsigned char ch1_intensity = rx_data[CH1_INTENSITY_BYTE];
  unsigned char ch2_intensity = rx_data[CH2_INTENSITY_BYTE];
  
  // 假设频率和波形是固定值（实际应用中应从设备读取）
  unsigned int frequency = 100; // 100Hz
  unsigned char waveform = 1;   // 1代表方波
  
  // 构建状态信息字符串
  String status_msg = "<STATUS,";
  status_msg += String(ch1_state ? 1 : 0) + ",";
  status_msg += String(ch2_state ? 1 : 0) + ",";
  status_msg += String(ch1_intensity) + ",";
  status_msg += String(ch2_intensity) + ",";
  status_msg += String(frequency) + ",";
  status_msg += String(waveform) + "\r\n>";
  
  // 发送状态信息
  Serial.print(status_msg);
}
