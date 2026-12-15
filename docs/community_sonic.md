# Community SONiC with stock Golden Config

Golden Config already has the two extension points needed to back up, render and check compliance for a
YANG-modeled, API-first device such as community SONiC. Nothing in the app changes:

- A **custom dispatcher** (`custom_dispatcher`) replaces how the backup and intended files are made.
- A **custom compliance function** (`get_custom_compliance`) replaces how a rule compares them.

| File | Role |
| --- | --- |
| `gc_extensions/community_sonic/dispatcher.py` | `RestconfSonic`: extends the [RESTCONF dispatcher](restconf.md) to take its paths from the compliance rules, and stores rendered templates as the same canonical JSON. |
| `gc_extensions/community_sonic/compliance.py` | `custom_compliance`: compares a JSON rule's keys after normalizing YANG JSON encoding. `gc_extensions.compliance.custom_compliance` calls it for `json` rules. |

## How it fits together

1. **Backup.** For each JSON rule on the device's platform, every line of **Config to Match** is a top-level
   `module:container` key, such as `sonic-vlan:sonic-vlan`. The dispatcher GETs
   `/restconf/data/sonic-vlan:sonic-vlan` for each one and writes all responses into one JSON file with sorted
   keys. An empty container is stored as `{}`. Adding a rule adds a RESTCONF path to the backup.
2. **Intended.** The template renders YAML, which is far easier to write in Jinja than JSON. The dispatcher
   renders it with Golden Config's stock Jinja environment, filters and GraphQL data, then stores it as the same
   canonical JSON, so the backup and intended files diff line for line in Git and in the device's
   configuration diff.
3. **Compliance.** Golden Config's stock JSON rule extracts each rule's keys from both files. With **Custom
   Compliance** checked, `custom_compliance` compares them after normalizing what the encodings disagree on:
    - A missing key equals `{}`: a device returns nothing for an empty container, and a template that
      configures nothing renders nothing.
    - Scalars compare as text: RFC 7951 encodes some integers as strings, while YAML keeps the type of its data.
    - List order is ignored unless **Config Ordered** is checked, since SONiC lists are keyed.

   **Missing** and **Extra** list the paths that differ, for example
   `root['sonic-port:sonic-port']['PORT']['PORT_LIST'][0]['mtu']`.

## Setup

1. Enable RESTCONF on the device (`sonic-mgmt-framework`).
2. Create a Platform with the network driver `community_sonic`. Give the device a primary IP address and a Secrets Group
   holding its username and password, and use a Nornir credentials class that reads Secrets Groups.
3. Add a config context scoped to the platform:

    ```json
    {"restconf": {"port": 443, "verify": false}}
    ```

    `restconf.root` (default `/restconf/data`) changes the RESTCONF root, and `restconf.paths`, a list of full
    paths, replaces the paths derived from the rules.

4. Point Golden Config at the dispatcher and the compliance function. Install this package where Nautobot and its workers run (`pip install git+https://github.com/jeffkala/nautobot-app-gc-extensions.git`):

    ```python
    PLUGINS_CONFIG = {
        "nautobot_plugin_nornir": {
            "nornir_settings": {
                "credentials": "nautobot_plugin_nornir.plugins.credentials.nautobot_secrets.CredentialsNautobotSecrets",
            },
        },
        "nautobot_golden_config": {
            "custom_dispatcher": {"community_sonic": "gc_extensions.community_sonic.dispatcher.RestconfSonic"},
            "get_custom_compliance": "gc_extensions.compliance.custom_compliance",
        },
    }
    ```

5. Add the templates to the Jinja repository. With `jinja_path_template` set to
   `{{ obj.platform.network_driver }}.j2`, SONiC devices render `community_sonic.j2`, which includes one snippet per YANG
   module from `community_sonic/`. Each snippet renders one top-level key in YAML. Working templates, with the compliance
   features and rules as Golden Config properties under `golden_config/`, are in
   [home-gc-templates](https://github.com/jeffkala/home-gc-templates). Or create the rules in the UI:

    | Feature | Config Type | Config to Match | Custom Compliance |
    | --- | --- | --- | --- |
    | port | JSON | `sonic-port:sonic-port` | checked |
    | interface | JSON | `sonic-interface:sonic-interface` | checked |
    | vlan | JSON | `sonic-vlan:sonic-vlan` | checked |
    | portchannel | JSON | `sonic-portchannel:sonic-portchannel` | checked |

6. Run **Backup Configurations**, **Generate Intended Configurations** and **Perform Configuration
   Compliance**.

## Limits

- One file per device: each rule compares one or more whole YANG modules from it, not a deeper path.
- Remediation and config plans are not covered; a JSON Patch remediation would be the next custom function.
- Config Remove and Config Replace apply to the JSON text. Use Config Replace to redact values; a removed line
  breaks the JSON.
- Templates are not validated against the YANG models. A `generate_config` override could run them through
  libyang before writing.
