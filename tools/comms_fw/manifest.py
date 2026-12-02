"""Write <name>.bin.b64 masters + manifest.json for the Comms Lab flasher. Usage: manifest.py <bin_dir> <firmware_dir>"""
import base64, hashlib, json, os, sys
src, dst = sys.argv[1], sys.argv[2]
T = [("xiao_esp32s3", "Seeed XIAO ESP32-S3 + Wio-SX1262", "ESP32-S3", "SX1262", [{"vid": "0x303A", "pid": "0x1001"}]),
     ("heltec_v3", "Heltec WiFi LoRa 32 V3", "ESP32-S3", "SX1262", [{"vid": "0x10C4", "pid": "0xEA60"}]),
     ("esp32_generic", "Generic ESP32 LoRa board (SX1276 or SX1262)", "ESP32", "SX1276/SX1262", [{"vid": "0x1A86"}, {"vid": "0x10C4"}, {"vid": "0x0403"}])]
targets = []
for tid, name, chip, radio, usb in T:
    fn = f"bn-comms-1.0.0-{tid}.bin"
    b = open(os.path.join(src, fn), "rb").read()
    open(os.path.join(dst, fn + ".b64"), "w").write(base64.b64encode(b).decode())
    targets.append({"id": tid, "name": name, "chip": chip, "radio": radio, "usb": usb, "version": "1.0.0", "offset": "0x0",
                    "file": fn, "url": f"/comms/assets/firmware/{fn}", "size": len(b), "sha256": hashlib.sha256(b).hexdigest()})
m = {"brand": "BLACKOUT.NETWORK", "product": "Comms", "version": "1.0.0", "protocol": "BN1", "baud": 115200,
     "radio": {"freq_mhz": 915.0, "bw_khz": 125, "sf": 9, "cr": "4/7", "sync_word": "0x34", "tx_dbm": 20},
     "nrf52_usb_vids": ["0x239A", "0x1915"], "targets": targets}
json.dump(m, open(os.path.join(dst, "manifest.json"), "w"), indent=2)
print("wrote", len(targets), "targets")
