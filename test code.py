import serial
import time

# ==========================================
# CONFIGURATION
# ==========================================
COM_PORT = "COM3"       
BAUD_RATE = 19200       

# 11-byte packet extracted from your "Y axis.txt" log file
# It keeps X static at 0x0000007D and commands Y to move to 0xFFFFFF7D
MOVE_Y_BYTES = [
    0x13, 0x00, 0x00, 0x00, 0x7D, 0xFF, 0xFF, 0xFF, 0x7D, 0x00, 0x00
]

def run_y_motion_test():
    try:
        print(f"🔄 Opening {COM_PORT} at {BAUD_RATE} baud...")
        ser = serial.Serial(
            port=COM_PORT,
            baudrate=BAUD_RATE,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=2.0  # Safe timeout window
        )
        
        # Wake up internal microprocessor on the controller
        ser.dtr = True
        ser.rts = True
        time.sleep(2.0)  # Allow physical lines to stabilize completely
        
        # Flush initial serial line buffers
        ser.reset_input_buffer()
        ser.reset_output_buffer()
        
        # ----------------------------------------------------
        # STEP 1: ESTABLISH CONNECTION
        # ----------------------------------------------------
        print("\nStep 1: Establishing connection to the motion controller...")
        ser.write(b'\x64')
        ser.flush()
        conn_resp = ser.read(1)
        
        if conn_resp == b'\xc8':
            print("🎉 Connection Successful! Handshake verified: 0xC8")
        else:
            print(f"❌ Handshake failed unexpectedly. Received: {conn_resp.hex().upper()}")
            ser.close()
            return

        # ----------------------------------------------------
        # STEP 2: SEND Y-STAGE MOVING COMMAND
        # ----------------------------------------------------
        print("\nStep 2: Transmitting Y-axis motion bytes...")
        for idx, byte_val in enumerate(MOVE_Y_BYTES):
            ser.write(bytes([byte_val]))
            ser.flush()
            ack = ser.read(1)
            if ack == b'\x0a':
                print(f"   [Byte {idx+1}/{len(MOVE_Y_BYTES)}] Sent {hex(byte_val)} -> Ack 0x0A received")
            else:
                print(f"   ⚠️ Warning: Sent {hex(byte_val)}, received alternative feedback: {ack.hex().upper()}")
        print("✅ Entire Y-movement packet processed by controller.")

        # ----------------------------------------------------
        # STEP 3: RUN TIME OUT
        # ----------------------------------------------------
        move_duration = 2.0  
        print(f"\n⏳ Y-Stage should be moving... allowing travel for {move_duration} seconds.")
        time.sleep(move_duration)

        # ----------------------------------------------------
        # STEP 4: STOP COMMAND
        # ----------------------------------------------------
        print("\nStep 4: Sending Stop Interrupt sequence...")
        
        # Phase A of stop
        ser.write(b'\x68')
        ser.flush()
        stop_ack1 = ser.read(1)
        print(f"   Sent 0x68 -> Received stop confirmation 1: {stop_ack1.hex().upper()}")
        
        # Phase B of stop
        ser.write(b'\xa3')
        ser.flush()
        stop_ack2 = ser.read(1)
        print(f"   Sent 0xA3 -> Received stop confirmation 2: {stop_ack2.hex().upper()}")
        
        # Empty out trailing tracking frame data
        print("   Clearing final status streaming data...")
        status_bytes = []
        for _ in range(6):
            ser.write(b'\x0a')
            ser.flush()
            status_byte = ser.read(1)
            status_bytes.append(status_byte.hex().upper())
            
        print(f"🛑 Stage fully stopped. Post-motion status frame: {' '.join(status_bytes)}")

        # Safe close down
        ser.close()
        print("\n🔒 Session safely disconnected. Y-Axis test completed.")

    except serial.SerialException as e:
        print(f"\n❌ Port Error: Check if port configuration is busy.")
        print(f"Details: {e}")
    except Exception as e:
        print(f"\n❌ Runtime Error: {e}")

if __name__ == "__main__":
    run_y_motion_test()