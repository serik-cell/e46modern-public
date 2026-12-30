# First read-only contact: checklist

This checklist is for the human. Agents never open the COM port and never run `e46_first_contact.py`.

## A. At the desk (cable not in the car)

1. **Check the switch with a multimeter.** Unplug the cable from both the car and the PC. Find the switch position where OBD pins 7 and 8 are connected (continuity). That is the position for this car. Switch labels differ between cable makers, and the seller's own guides contradict each other, so trust the meter, not the label.
2. **Let Windows install the driver.** Plug the cable into the laptop while it is online. Windows Update normally installs the FTDI driver (version 2.12.36.20, WHQL) by itself. Then check Device Manager → Ports (COM & LPT) → "USB Serial Port (COMn)".
   - If the device sits under "Other devices" with no driver, look in Settings → Windows Update → Advanced options → Optional updates → Driver updates.
   - The fallback is FTDI's own page, opened in a browser: <https://ftdichip.com/drivers/vcp-drivers/>. Installing from there needs a UAC prompt.
3. **Run the preflight check.** Use the [PowerShell setup](ms43-reader.md#at-home).
   Run `& $py "$t\e46_preflight.py"` and keep the window open.
   Preflight reports the COM port, serial number and potential FTDI issues.
   Keep the output private and investigate any warnings before connecting.
4. The COM number should be 9 or lower. The latency timer can stay at 16 ms for this project's tools.

## B. At the car

1. **Check under the bonnet once.** This project assumes only the 16-pin socket in the driver's footwell. If a round 20-pin connector is found at the right rear of the engine bay, its cap must be fully screwed on, and the plan has to change.
2. Connect a battery charger or support unit for any session longer than a few minutes. Plug the laptop into mains power.
3. Set the switch to the bridged position before plugging into the car. Never move it while it is plugged in.
4. Connect the cable to the car first, then to the laptop.
5. Ignition to position II, engine off.
6. Read the modem lines with `& $py "$t\e46_preflight.py" --open-port COMn`. DSR usually shows ignition (terminal 15) on these cables.
7. Run `& $py "$t\e46_first_contact.py" --port COMn` and type the confirmation phrase `READ ONLY IDENT`. It sends exactly one identification request (`12 04 00 16`) to the engine ECU and records the raw answer in `%LOCALAPPDATA%\e46modern\sessions\`.
8. Ignition off. Disconnect the cable from the laptop, then from the car.

## What success looks like

- The 4 echo bytes match what was sent. This proves the cable's K-Line side is powered and connected.
- A response from address `0x12` arrives with a valid checksum and status `A0`.
- Only after that is vehicle communication considered verified. Keep the result private.

## Never during this phase

- Clearing fault memory or adaptations. That destroys the baseline evidence.
- Actuator tests, VANOS adjustment-time or tightness tests, system checks.
- Coding, programming, flashing, or anything involving EWS (immobiliser) synchronisation.
