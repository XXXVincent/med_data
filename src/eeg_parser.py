class EEGDataParser:
    def __init__(self, num_channels=8, sample_rate=250):
        self.sample_rate = sample_rate
        self.num_channels = num_channels
        
        # TGAM Protocol Constants
        self.PARSER_CODE_POOR_SIGNAL = 2
        self.PARSER_CODE_HEARTRATE = 3
        self.PARSER_CODE_CONFIGURATION = 4
        self.PARSER_CODE_RAW = 128
        self.PARSER_CODE_DEBUG_ONE = 132
        self.PARSER_CODE_DEBUG_TWO = 133
        self.PARSER_CODE_EEG_POWER = 131
        
        self.PST_PACKET_CHECKSUM_FAILED = -2
        self.PST_NOT_YET_COMPLETE_PACKET = 0
        self.PST_PACKET_PARSED_SUCCESS = 1
        
        self.MESSAGE_READ_RAW_DATA_PACKET = 17
        self.MESSAGE_READ_DIGEST_DATA_PACKET = 18
        
        self.RAW_DATA_BYTE_LENGTH = 2
        self.EEG_DEBUG_ONE_BYTE_LENGTH = 5
        self.EEG_DEBUG_TWO_BYTE_LENGTH = 3
        
        self.PARSER_SYNC_BYTE = 0xAA
        self.PARSER_EXCODE_BYTE = 0x55
        self.MULTI_BYTE_CODE_THRESHOLD = 127
        
        # Parser states
        self.PARSER_STATE_SYNC = 1
        self.PARSER_STATE_SYNC_CHECK = 2
        self.PARSER_STATE_PAYLOAD_LENGTH = 3
        self.PARSER_STATE_PAYLOAD = 4
        self.PARSER_STATE_CHKSUM = 5
        
        # Parser state variables
        self.parser_status = self.PARSER_STATE_SYNC
        self.payload_length = 0
        self.payload_bytes_received = 0
        self.payload_sum = 0
        self.checksum = 0
        self.payload = bytearray(256)
        
        # Parsed data storage
        self.parsed_data = {
            'raw_wave': None,
            'signal_quality': None,
            'heart_rate': None,
            'config': None,
            'timestamp': None
        }
        
        self.collected_frames = []
    
    def set_config(self, num_channels=None, sample_rate=None, start_marker=None, end_marker=None):
        """配置解析器参数"""
        if num_channels:
            self.num_channels = num_channels
        if sample_rate:
            self.sample_rate = sample_rate
        # TGAM protocol uses fixed markers, ignoring start_marker and end_marker parameters
    
    def parse_data(self, raw_data):
        """解析原始数据，返回解析后的EEG数据"""
        parsed_frames = []
        
        for byte in raw_data:
            result = self.parse_byte(byte)
            if result == self.PST_PACKET_PARSED_SUCCESS:
                # Create a copy of parsed data with timestamp
                frame_data = {
                    'raw_wave': self.parsed_data['raw_wave'],
                    'signal_quality': self.parsed_data['signal_quality'],
                    'heart_rate': self.parsed_data['heart_rate'],
                    'config': self.parsed_data['config'],
                    'timestamp': self._get_timestamp()
                }
                parsed_frames.append(frame_data)
        
        return parsed_frames
    
    def parse_byte(self, buffer):
        """解析单个字节"""
        return_value = self.PST_NOT_YET_COMPLETE_PACKET
        
        if isinstance(buffer, bytes):
            buffer = buffer[0]
        
        switch_case = {
            self.PARSER_STATE_SYNC: self._parse_state_sync,
            self.PARSER_STATE_SYNC_CHECK: self._parse_state_sync_check,
            self.PARSER_STATE_PAYLOAD_LENGTH: self._parse_state_payload_length,
            self.PARSER_STATE_PAYLOAD: self._parse_state_payload,
            self.PARSER_STATE_CHKSUM: self._parse_state_chksum
        }
        
        return_value = switch_case[self.parser_status](buffer)
        return return_value
    
    def _parse_state_sync(self, buffer):
        """解析同步状态"""
        if (buffer & 0xFF) == self.PARSER_SYNC_BYTE:
            self.parser_status = self.PARSER_STATE_SYNC_CHECK
        return self.PST_NOT_YET_COMPLETE_PACKET
    
    def _parse_state_sync_check(self, buffer):
        """解析同步校验状态"""
        if (buffer & 0xFF) == self.PARSER_SYNC_BYTE:
            self.parser_status = self.PARSER_STATE_PAYLOAD_LENGTH
        else:
            self.parser_status = self.PARSER_STATE_SYNC
        return self.PST_NOT_YET_COMPLETE_PACKET
    
    def _parse_state_payload_length(self, buffer):
        """解析负载长度状态"""
        self.payload_length = (buffer & 0xFF)
        self.payload_bytes_received = 0
        self.payload_sum = 0
        self.parser_status = self.PARSER_STATE_PAYLOAD
        return self.PST_NOT_YET_COMPLETE_PACKET
    
    def _parse_state_payload(self, buffer):
        """解析负载状态"""
        self.payload[self.payload_bytes_received] = buffer
        self.payload_bytes_received += 1
        self.payload_sum += (buffer & 0xFF)
        
        if self.payload_bytes_received < self.payload_length:
            return self.PST_NOT_YET_COMPLETE_PACKET
        
        self.parser_status = self.PARSER_STATE_CHKSUM
        return self.PST_NOT_YET_COMPLETE_PACKET
    
    def _parse_state_chksum(self, buffer):
        """解析校验和状态"""
        self.checksum = (buffer & 0xFF)
        self.parser_status = self.PARSER_STATE_SYNC
        
        calculated_checksum = ((self.payload_sum ^ 0xFFFFFFFF) & 0xFF)
        if self.checksum != calculated_checksum:
            print("CheckSum ERROR!!")
            return self.PST_PACKET_CHECKSUM_FAILED
        else:
            self._parse_packet_payload()
            return self.PST_PACKET_PARSED_SUCCESS
    
    def _parse_packet_payload(self):
        """解析数据包负载"""
        i = 0
        extended_code_level = 0
        
        while i < self.payload_length:
            extended_code_level += 1
            
            # Count extended code bytes
            while self.payload[i] == self.PARSER_EXCODE_BYTE:
                i += 1
            
            code = self.payload[i] & 0xFF
            i += 1
            
            if code > self.MULTI_BYTE_CODE_THRESHOLD:
                value_bytes_length = self.payload[i] & 0xFF
                i += 1
            else:
                value_bytes_length = 1
            
            if code == self.PARSER_CODE_RAW:
                if value_bytes_length == self.RAW_DATA_BYTE_LENGTH:
                    high_order_byte = self.payload[i]
                    low_order_byte = self.payload[i + 1]
                    raw_wave_data = self._get_raw_wave_value(high_order_byte, low_order_byte)
                    self.parsed_data['raw_wave'] = raw_wave_data
                i += value_bytes_length
            else:
                if code == self.PARSER_CODE_POOR_SIGNAL:
                    self.parsed_data['signal_quality'] = self.payload[i] & 0xFF
                    i += value_bytes_length
                elif code == self.PARSER_CODE_EEG_POWER:
                    # EEG power data parsing (8 values: delta, theta, low-alpha, high-alpha, low-beta, high-beta, low-gamma, high-gamma)
                    i += value_bytes_length
                elif code == self.PARSER_CODE_CONFIGURATION:
                    self.parsed_data['config'] = self.payload[i] & 0xFF
                    i += value_bytes_length
                elif code == self.PARSER_CODE_HEARTRATE:
                    self.parsed_data['heart_rate'] = self.payload[i] & 0xFF
                    i += value_bytes_length
                elif code == self.PARSER_CODE_DEBUG_ONE:
                    if value_bytes_length == self.EEG_DEBUG_ONE_BYTE_LENGTH:
                        i += value_bytes_length
                elif code == self.PARSER_CODE_DEBUG_TWO:
                    if value_bytes_length == self.EEG_DEBUG_TWO_BYTE_LENGTH:
                        i += value_bytes_length
    
    def _get_raw_wave_value(self, high_order_byte, low_order_byte):
        """计算原始脑波值"""
        # Sign-extend the signed high byte to the width of a signed int
        hi = high_order_byte
        if hi > 127:
            hi -= 256
        
        # Extend low to the width of an int, but keep exact bits instead of sign-extending
        lo = low_order_byte & 0xFF
        
        # Calculate raw value by appending the exact low bits to the sign-extended high bits
        value = (hi << 8) | lo
        return value
    
    def _get_timestamp(self):
        """获取当前时间戳"""
        import time
        return time.time()
    
    def reset_buffer(self):
        """重置缓冲区"""
        self.parser_status = self.PARSER_STATE_SYNC
        self.payload = bytearray(256)
        self.payload_length = 0
        self.payload_bytes_received = 0
        self.payload_sum = 0
        self.checksum = 0