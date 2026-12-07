import serial
import time

PORT = "COM3"
BAUD = 19200

def run_handshake(ser):
    print("[*] Running verified handshake sequence...")
    ser.reset_input_buffer()
    ser.reset_output_buffer()
    
    # Phase 1
    ser.write(b'\x64')
    if ser.read(1) != b'\xc8': return False
    
    # Phase 2: Configuration Profile
    profile = [0x13, 0x00, 0x01, 0x40, 0x7d, 0x00, 0x00, 0x00, 0x7d, 0x00, 0x00]
    for byte in profile:
        ser.write(bytes([byte]))
        ser.read(1)
        
    # Phase 3: Wait for hardware ready
    if ser.read(1) != b'\xaa': return False
    
    # Phase 4: Command Mode Sync
    ser.write(b'\xa3')
    if ser.read(1) != b'\xa4': return False
    
    # Phase 5: Buffer Purges
    for _ in range(6):
        ser.write(b'\x0a')
        ser.read(1)
        
    print("[======= HANDSHAKE LOCKED SUCCESSFULLY =======]")
    return True

def scan_safe_opcodes():
    try:
        ser = serial.Serial(PORT, BAUD, timeout=0.1)
    except Exception as e:
        print(f"[-] Could not open {PORT}: {e}")
        return

    time.sleep(2) # Allow port to settle
    
    if not run_handshake(ser):
        print("[-] Handshake failed during scanning initialization.")
        ser.close()
        return

    print("\n[*] Starting SAFE movement opcode scan (0x00 to 0xFF)...")
    print("[*] Using neutral data coordinates [0x05] to prevent handshake hijacking...")
    
    clean_discoveries = []

    for opcode in range(256):
        # Construct a safe test packet: [Opcode, X_High, X_Low, Y_High, Y_Low, Pen_State]
        # Using 0x05 ensures no 0x64, 0x13, 0xA3, or 0x0A pollute the stream
        test_packet = bytearray([opcode, 0x00, 0x05, 0x00, 0x05, 0x01])
        
        ser.reset_input_buffer() # Clear old bytes
        ser.write(test_packet)
        response = ser.read(1)
        
        if response:
            resp_hex = response.hex().upper()
            print(f"[+] Opcode 0x{opcode:02X} responded cleanly with: 0x{resp_hex}")
            clean_discoveries.append((opcode, resp_hex))
            time.sleep(0.02) 

    ser.close()
    print("\n[+] Safe Scan complete.")
    if clean_discoveries:
        print("--- CLEAN BLUEPRINT RESULTS ---")
        for op, resp in clean_discoveries:
            print(f" Target Opcode: 0x{op:02X} -> Returns: 0x{resp}")
    else:
        print("[-] No clean opcodes acknowledged. We may need to tweak packet length.")

if __name__ == "__main__":
    scan_safe_opcodes()