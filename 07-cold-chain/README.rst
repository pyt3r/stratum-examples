Cold Chain Control Tower
========================


A depot dashboard for refrigerated shipments: vaccines, tuna, and gelato. Temperatures drift, alarms fire, and an operator acknowledges or reroutes. Tailscale, Caddy, Komodo, and Dozzle share one VM. The control tower is already up when ``vmboot host create hub`` finishes.

This example boots **one** VM, ``coldchain-hub``. The app does not get its own tailnet device.

.. code-block:: text

    laptop on the tailnet
            |
            | HTTPS
            v
       coldchain-hub
            |
            +-- Caddy /          -> Komodo
            +-- Caddy /dozzle    -> Dozzle
            +-- Caddy /tower/    -> control tower
            +-- Komodo           -> Periphery -> tower stack


What you get
------------


Open ``https://coldchain-hub.<tailnet>.ts.net/tower/``.

- Watch vaccines, tuna, and gelato drift toward their limits.
- Acknowledge an alarm or reroute a shipment onto the backup reefer.
- Events stay in SQLite on the ``tower-data`` volume.

What you need
-------------


- `Vagrant <https://developer.hashicorp.com/vagrant/install>`_
- Python 3.12 or newer
- A Tailscale account
- macOS: ``brew install qemu`` and ``vagrant plugin install vagrant-qemu --plugin-version 0.8.0``
- Linux: ``sudo apt-get install -y qemu-system-x86 libvirt-daemon-system libvirt-clients``, membership in the ``libvirt`` group, and ``vagrant plugin install vagrant-libvirt --plugin-version 0.12.2``

The CLI, guest image, and box are pinned to ``0.0.20261228160637``. There is no image build, registry VM, or GHCR token in this lab. The app is standard-library Python mounted into ``python:3.12.16-slim``.

1. Define the lab
-----------------


The inventory is the lab. The other files are the control tower.

+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Idea       | File                                                                                                                             |
+============+==================================================================================================================================+
| Machine    | ``vm/inventory.toml`` names one VM, ``hub``, with ``core_vm = "hub"``. Hostname ``coldchain-hub``.                               |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Network    | The same inventory holds ``tailnet`` and ``name_prefix``. The guest joins as ``coldchain-hub`` with tag ``tag:coldchain-hub``.   |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Services   | ``vm/guest/stacks/tower/`` is the Compose stack. ``vm/guest/docker-admin/routes.Caddyfile`` puts ``/tower/`` in front of Komodo. |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Operations | ``vm/komodo/actions.json`` adds ``tower-status`` and ``tower-redeploy``.                                                         |
+------------+----------------------------------------------------------------------------------------------------------------------------------+


Set ``tailnet`` in ``vm/inventory.toml`` to your Tailscale tailnet name. It looks like ``tailxxxxxxx`` or ``example.ts.net`` without the ``.ts.net`` suffix. The inventory URLs still say ``replace-with-tailnet``; they are labels, and the guest hostname comes from ``name_prefix`` and the VM name.

On Linux, also set ``hosts.local.platform`` to ``"linux"``.

2. Connect
----------


The guest takes a Tailscale **OAuth client secret**.

#. Sign up at `tailscale.com <https://tailscale.com>`_ and install Tailscale on the computer that will run the VM. Sign in. Enable MagicDNS and HTTPS certificates.
#. In Access controls, add the guest tag to ``tagOwners``:

   .. code-block:: json

       "tagOwners": {
         "tag:coldchain-hub": ["autogroup:admin"]
       }


#. Open Settings > Trust credentials and create an OAuth client with **Devices > Core: write** and **Keys > Auth Keys: write**, limited to ``tag:coldchain-hub``.
#. Save the client secret in ``secrets/vms/hub/tailscale.env``:

   .. code-block:: bash

       mkdir -p secrets/vms/hub
       printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/hub/tailscale.env


``secrets/`` is gitignored. The secret stays on this machine.

From this directory, install the pinned CLI:

.. code-block:: bash

    python3.12 -m venv .venv
    .venv/bin/pip install -r requirements.txt


3. Create the VM
----------------


.. code-block:: bash

    .venv/bin/vmboot host create hub


The sidecar uses the OAuth client to mint a tagged auth key, registers ``coldchain-hub`` as a tailnet device, and stores that identity in a Docker volume. Later starts reuse the volume. vmboot writes the Komodo admin password into ``secrets/vms/hub/komodo.env``. Because this lab has no other stack server, create also registers the tower stack on ``coldchain-hub`` and deploys it.

``vmboot host render`` writes ``vm/machines/hub/profile.json`` with absolute paths from this checkout. That file is generated and gitignored.

4. Use the tower
----------------


Open:

- ``https://coldchain-hub.<tailnet>.ts.net/tower/``
- ``https://coldchain-hub.<tailnet>.ts.net/``
- ``https://coldchain-hub.<tailnet>.ts.net/dozzle``

Sign in to Komodo as ``admin`` with ``KOMODO_INIT_ADMIN_PASSWORD`` from ``secrets/vms/hub/komodo.env``. Run **tower-status** if you want the same health check from Komodo. Dozzle shows the tower logs, including alarm lines.

5. Operate
----------


Stop, start, and delete when you are done:

.. code-block:: bash

    .venv/bin/vmboot host stop hub
    .venv/bin/vmboot host start hub
    .venv/bin/vmboot host delete hub


A stop and start keeps the same disk and the same Tailscale identity. The shipment state comes back with the VM.

How it works
------------


Tailscale is the private door. Caddy splits one HTTPS name into Komodo, Dozzle, and the tower. Komodo deploys the tower stack onto this guest's Periphery. SQLite lives on the ``tower-data`` volume.

+-------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------+
| What happened                       | What survives                                                                                                                               |
+=====================================+=============================================================================================================================================+
| The tower container is recreated    | The ``tower-data`` volume.                                                                                                                  |
+-------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------+
| The Tailscale container restarts    | It reuses the saved identity. ``netns-watch`` restarts the containers that share its network.                                               |
+-------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------+
| The VM stops and starts             | Same disk, same identity, same SQLite volume.                                                                                               |
+-------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------+
| The VM is deleted and created again | A new Tailscale device. vmboot removes the old device first, so the hostname stays ``coldchain-hub``. The tower volume is gone with the VM. |
+-------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------+


Make it yours
-------------


Swap ``vm/guest/stacks/tower/`` for your own Compose service, keep the Caddy route, and add Komodo actions in ``vm/komodo/actions.json``.

Limits
------


This lab is one host and one VM. Komodo, Caddy, and the app share one Tailscale sidecar, so every path on ``coldchain-hub.<tailnet>.ts.net`` is the same device. vmboot will not place that VM in a cloud account.
