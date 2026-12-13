# System access: kernel to application

`system.*` tools let RIYA do what an administrator does on this computer. Linux first; on Windows and macOS a tool says it is not available on this system (process and hardware reads work through psutil).

Reads run at once. Changes ask first; format, partition, reboot, package changes, service changes and root commands are marked dangerous.

## One-time setup
Run `riya-full-access` once (it asks for your password one time). It gives passwordless sudo, a polkit allow rule, hardware groups and a readable kernel log.
`system.access_check` shows what is missing and the fix for each item. When sudo wants a password, RIYA says so in words and does not wait.

## Tools
- Root: `root_run`, `access_check`
- Kernel: `modules`, `module_info`, `module_load`, `module_unload`, `sysctl_get`, `sysctl_set`, `sysctl_persist`, `dmesg`, `kernel`, `drivers`, `hardware`, `temperatures`
- Processes: `processes`, `kill`, `renice`, `limit`, `who_uses`
- Services: `service_status`, `service_control`, `service_logs`, `failed_units`, `boot_time`, `timers`
- Packages: `pkg_search`, `pkg_install`, `pkg_remove`, `pkg_upgrade_all`, `pkg_held`, `pkg_autoremove`
- Disks: `disks`, `disk_usage`, `disk_health`, `mount`, `unmount`, `disk_format`, `disk_partition`
- Network: `firewall_status`, `firewall_rule`, `hosts`, `hosts_add`, `dns`, `routes`, `interface`
- Power: `power_profile`, `power_profile_set`, `power_action`, `battery_health`, `firmware_updates`, `firmware_install`
- Users: `users`, `add_to_group`, `last_logins`

## Say it
"how hot is my laptop", "what's using my CPU", "is anything failing", "any kernel errors", "how much disk is left", "update my laptop".

## Safety
- Commands run as argument lists; names, devices and paths are validated.
- `disk_format` and `disk_partition` need the device repeated as `confirm_device` and refuse anything mounted.
- `root_run` refuses the never-allowed list (wiping disks, `rm -rf /`).
- Tests use a fake runner; nothing runs as root in CI.
