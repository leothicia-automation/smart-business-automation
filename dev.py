
import subprocess
import sys
import time
import webbrowser

processes = []

try:
    print("Demarrage de FastAPI...")
    api = subprocess.Popen([
        sys.executable, "-m", "uvicorn",
        "app.main:app", "--reload",
        "--reload-exclude", "dev.py"
    ])
    processes.append(api)

    time.sleep(3)

    print("Demarrage de BrowserSync...")
    browser = subprocess.Popen(
        'browser-sync start --proxy "127.0.0.1:8000" --files "static/**/*" --port 3000',
        shell=True
    )
    processes.append(browser)

    time.sleep(4)

    print("Ouverture de Chrome...")
    webbrowser.open("http://localhost:3000/dashboard")

    print("SmartLead AI Pro est lance !")
    print("CTRL + C pour arreter.")

    while True:
        time.sleep(1)

except KeyboardInterrupt:
    print("Arret de SmartLead AI Pro...")

finally:
    for process in processes:
        process.terminate()
    print("Application arretee.")
