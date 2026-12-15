# Community SONiC over SSH

`gc_extensions.community_sonic_ssh.dispatcher.NetmikoSonic` manages community SONiC over an SSH shell session.
Community SONiC has no configuration CLI to push text into: its configuration lives in the Redis CONFIG_DB, and
`config_db.json` holds only the startup copy. So the dispatcher works in JSON:

| Method | Job | What it runs |
| --- | --- | --- |
| `get_config` | Backup | `show runningconfiguration all`, stored as indented JSON. |
| `merge_config` | Deploy config plans | `config apply-patch` with a JSON Patch (RFC 6902). |
| `replace_config` | Replace | `config replace` with a full `config_db.json` document. |

Both pushes take a checkpoint first, roll back to it when the change fails, and keep it for troubleshooting.
A successful push deletes the checkpoint and runs `config save`. The file is uploaded through the shell, in base64
chunks, so no SCP or SFTP is needed.

Compare its backups with JSON compliance rules, one CONFIG_DB table per line of **Config to Match**, such as `PORT`
or `VLAN`.

Unlike the [RESTCONF dispatcher](community_sonic.md), it needs no `sonic-mgmt-framework` on the device, only SSH.

## Setup

1. Give the device a primary IP address and a Secrets Group with its username and password.
2. Give the SSH user password-less sudo, or let Netmiko's enable mode enter a root shell with `sudo -s` and the
   enable secret, as set by `NORNIR_NAUTOBOT_NETMIKO_ENABLE_DEFAULT` (on by default). Every privileged command
   runs through `sudo -n`.
3. Map the platform's network driver to the dispatcher:

    ```python
    "custom_dispatcher": {"community_sonic": "gc_extensions.community_sonic_ssh.dispatcher.NetmikoSonic"},
    ```

The Netmiko connection is opened with the `linux` device type: Netmiko has no type for the bash shell of
community SONiC, and `dell_sonic` and `edgecore_sonic` expect the Klish CLI of Enterprise SONiC.

## Config plans

A config plan's text is what `merge_config` receives, so for this platform it must be a JSON Patch array, for
example:

```json
[{"op": "replace", "path": "/PORT/Ethernet0/mtu", "value": "9100"}]
```

An empty array changes nothing. A config that is not a JSON array fails before connecting to the device.
