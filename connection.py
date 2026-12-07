import serial
# Try opening the port directly
ser = serial.Serial('COM3', 115200, timeout=1) 
print(ser.is_open) # Should print True