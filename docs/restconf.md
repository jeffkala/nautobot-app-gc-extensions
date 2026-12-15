# RESTCONF dispatcher

`gc_extensions.restconf.dispatcher.RestconfDefault` backs up a device over RESTCONF. It GETs each configured path
and writes the responses as one JSON document, sorted by key, so unchanged data gives an unchanged file. Use JSON
compliance rules against the backup, with one top-level key, such as `ietf-system:system`, per rule.

## Settings

Set a `restconf` key in config context, normally on a context scoped to the platform:

| Key | Default | Meaning |
| --- | --- | --- |
| `port` | `443` | HTTPS port of the RESTCONF server. `check_connectivity` tests this port. |
| `verify` | `true` | Verify the server's TLS certificate. |
| `paths` | `["/restconf/data/ietf-system:system"]` | Full RESTCONF paths to back up. |

The credentials are the device's Nornir username and password, for example from its Secrets Group.

An empty container, answered with `404`, `204` or an empty body, is stored as `{}` under the path's last segment.
Any other error response fails the backup.

Config Remove and Config Replace apply to the JSON text. Use Config Replace to redact values; a removed line
breaks the JSON.

## Example: Arista EOS

```text
security pki certificate generate self-signed restconf.crt key restconf.key generate rsa 2048 parameters common-name restconf
!
management security
   ssl profile restconf
      certificate restconf.crt key restconf.key
!
management api restconf
   transport https test
      ssl profile restconf
      port 6020
```

```json
{"restconf": {"port": 6020, "verify": false, "paths": ["/restconf/data/openconfig-system:system"]}}
```

```python
"custom_dispatcher": {"arista_eos": "gc_extensions.restconf.dispatcher.RestconfDefault"},
```

Arista's default RESTCONF port, 6020, may need to be allowed in the control-plane ACL.

## Changes from the Golden Config discussion version

This dispatcher started as the example in
[nautobot-app-golden-config discussion #918](https://github.com/nautobot/nautobot-app-golden-config/discussions/918):

- `get_config` returns the configuration as JSON text. The example returned a dict, so Golden Config stored its
  Python representation in the backup field, and Config Remove and Config Replace failed on it.
- The port, TLS verification and paths come from config context instead of being hard-coded.
- Several paths make one document, and empty containers are stored as `{}`.
- `check_connectivity` tests the RESTCONF port instead of SSH.
