Home Operations
===============


A house dashboard on one VM. HVAC, leak, door, and alarm readings are simulated. Service health is live. Tailscale, Caddy, Komodo, and Dozzle share that VM. The dashboard is already up when ``vmboot host create hub`` finishes.

This example boots **one** VM, ``homeops-hub``. The app does not get its own tailnet device. Recovery drills belong to example ``03``. This lab is the house board.

.. code-block:: text

    laptop on the tailnet
            |
            | HTTPS
            v
       homeops-hub
            |
            +-- Caddy /home/   -> home dashboard
            +-- Caddy /        -> Komodo
            +-- Caddy /dozzle  -> Dozzle
            +-- Komodo         -> Periphery -> home stack


What you will see
-----------------


Open ``https://homeops-hub.<tailnet>.ts.net/home/``.

- **Overview** shows simulated HVAC, leak, door, and alarm readings, plus live notes about what is healthy, broken, or waiting on you.
- **Services** runs real HTTP checks of sensors, Komodo, and Dozzle.
- **Actions** names the Komodo procedures. The page itself has no Docker socket and no Komodo login.

House readings are labeled simulated. Service health is labeled live.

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


The inventory is the lab. The other files are the house.

+------------+--------------------------------------------------------------------------------------------------------------------------------+
| Idea       | File                                                                                                                           |
+============+================================================================================================================================+
| Machine    | ``vm/inventory.toml`` names one VM, ``hub``, with ``core_vm = "hub"``. Hostname ``homeops-hub``.                               |
+------------+--------------------------------------------------------------------------------------------------------------------------------+
| Network    | The same inventory holds ``tailnet`` and ``name_prefix``. The guest joins as ``homeops-hub`` with tag ``tag:homeops-hub``.     |
+------------+--------------------------------------------------------------------------------------------------------------------------------+
| Services   | ``vm/guest/stacks/home/`` is the Compose stack. ``vm/guest/docker-admin/routes.Caddyfile`` puts ``/home/`` in front of Komodo. |
+------------+--------------------------------------------------------------------------------------------------------------------------------+
| Operations | ``vm/komodo/actions.json`` adds ``home-status``, ``home-restart-sensors``, and ``home-redeploy``.                              |
+------------+--------------------------------------------------------------------------------------------------------------------------------+


Set ``tailnet`` in ``vm/inventory.toml`` to your Tailscale tailnet name. It looks like ``tailxxxxxxx`` or ``example.ts.net`` without the ``.ts.net`` suffix. The inventory URLs still say ``replace-with-tailnet``; they are labels, and the guest hostname comes from ``name_prefix`` and the VM name.

On Linux, also set ``hosts.local.platform`` to ``"linux"``.

2. Connect
----------


The guest takes a Tailscale **OAuth client secret**.

#. Sign up at `tailscale.com <https://tailscale.com>`_ and install Tailscale on the computer that will run the VM. Sign in. Enable MagicDNS and HTTPS certificates.
#. In Access controls, add the guest tag to ``tagOwners``:

   .. code-block:: json

       "tagOwners": {
         "tag:homeops-hub": ["autogroup:admin"]
       }


#. Open Settings > Trust credentials and create an OAuth client with **Devices > Core: write** and **Keys > Auth Keys: write**, limited to ``tag:homeops-hub``.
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


The sidecar uses the OAuth client to mint a tagged auth key, registers ``homeops-hub`` as a tailnet device, and stores that identity in a Docker volume. Later starts reuse the volume. vmboot writes the Komodo admin password into ``secrets/vms/hub/komodo.env``. Because this lab has no other stack server, create also registers the home stack on ``homeops-hub`` and deploys it.

``vmboot host render`` writes ``vm/machines/hub/profile.json`` with absolute paths from this checkout. That file is generated and gitignored.

4. Monitor
----------


Open:

- ``https://homeops-hub.<tailnet>.ts.net/home/``
- ``https://homeops-hub.<tailnet>.ts.net/``
- ``https://homeops-hub.<tailnet>.ts.net/dozzle``

Sign in to Komodo as ``admin`` with ``KOMODO_INIT_ADMIN_PASSWORD`` from ``secrets/vms/hub/komodo.env``. Run **home-status** if you want the same checks from Komodo. Dozzle shows the home and sensors logs. The dashboard stores events in SQLite on the ``home-data`` volume.

5. Operate
----------


Stop, start, and delete when you are done:

.. code-block:: bash

    .venv/bin/vmboot host stop hub
    .venv/bin/vmboot host start hub
    .venv/bin/vmboot host delete hub


A stop and start keeps the same disk and the same Tailscale identity. The dashboard and the event history come back with the VM.

How it works
------------


Tailscale is the private door. Caddy splits one HTTPS name into the dashboard, Komodo, and Dozzle. Komodo deploys the home stack onto this guest's Periphery. Dozzle shows the logs.

+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+
| What happened                       | What survives                                                                                                                             |
+=====================================+===========================================================================================================================================+
| The sensors container is recreated  | The dashboard stays up. The event history stays on ``home-data``.                                                                         |
+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+
| The Tailscale container restarts    | It reuses the saved identity. ``netns-watch`` restarts the containers that share its network.                                             |
+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+
| The VM stops and starts             | Same disk, same identity, same SQLite volume.                                                                                             |
+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+
| The VM is deleted and created again | A new Tailscale device. vmboot removes the old device first, so the hostname stays ``homeops-hub``. The event volume is gone with the VM. |
+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+


Make it yours
-------------


Swap ``vm/guest/stacks/home/`` for your own Compose service, keep the Caddy route, and add Komodo actions in ``vm/komodo/actions.json``. A second VM is another ``[[vms]]`` block. Once another guest can take stacks, vmboot deploys those stacks there and leaves the core VM as the control plane.

Limits
------


This lab is one host and one VM. Komodo, Caddy, and the app share one Tailscale sidecar, so every path on ``homeops-hub.<tailnet>.ts.net`` is the same device. vmboot will not place that VM in a cloud account.
