Multi VM
========


A notes server split across two VMs. ``hub`` is the Komodo core. ``app`` is a second guest that receives the notes stack. Create deploys that stack onto ``app``, not onto the core.

This example boots **two** VMs: ``multi-hub`` and ``multi-app``. Each guest has its own Tailscale tag and OAuth client.

.. code-block:: text

    laptop on the tailnet
            |
            | HTTPS
            +-- multi-hub  -> Komodo, Dozzle
            |
            +-- multi-app  -> Caddy /notes/ -> notes
                                  ^
                                  |
                             Komodo on hub deploys the stack


What you get
------------


Open ``https://multi-app.<tailnet>.ts.net/notes/``.

- Add a note, edit it, and delete it.
- Notes stay in SQLite on the ``notes-data`` volume on ``multi-app``.
- Komodo and Dozzle stay on ``multi-hub``.

Caddy on a managed guest already serves HTTPS on that guest's Tailscale name. The app overlay replaces the default Caddy routes so ``multi-app`` opens the notes app.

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


The inventory is the lab. The other files are the notes server.

+------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Idea       | File                                                                                                                                                          |
+============+===============================================================================================================================================================+
| Machines   | ``vm/inventory.toml`` names ``hub`` and ``app``, with ``core_vm = "hub"``. Hostnames ``multi-hub`` and ``multi-app``.                                         |
+------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Network    | The same inventory holds ``tailnet`` and ``name_prefix``. Tags are ``tag:multi-hub`` and ``tag:multi-app``.                                                   |
+------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Services   | ``vm/guest/stacks/notes/`` is the Compose stack. The app overlay ``vm/machines/app/overlay/docker-admin/routes.Caddyfile`` puts ``/notes/`` on ``multi-app``. |
+------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Operations | ``vm/komodo/actions.json`` adds ``notes-status`` and ``notes-redeploy`` on ``multi-app``.                                                                     |
+------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------+


Set ``tailnet`` in ``vm/inventory.toml`` to your Tailscale tailnet name. It looks like ``tailxxxxxxx`` or ``example.ts.net`` without the ``.ts.net`` suffix. The inventory URLs still say ``replace-with-tailnet``; they are labels, and the guest hostname comes from ``name_prefix`` and the VM name.

On Linux, also set ``hosts.local.platform`` to ``"linux"``.

2. Connect
----------


Each guest takes a Tailscale **OAuth client secret**.

#. Sign up at `tailscale.com <https://tailscale.com>`_ and install Tailscale on the computer that will run the VMs. Sign in. Enable MagicDNS and HTTPS certificates.
#. In Access controls, add both guest tags to ``tagOwners``:

   .. code-block:: json

       "tagOwners": {
         "tag:multi-hub": ["autogroup:admin"],
         "tag:multi-app": ["autogroup:admin"]
       }


#. Open Settings > Trust credentials and create two OAuth clients. Each client has **Devices > Core: write** and **Keys > Auth Keys: write**, limited to that guest's tag.
#. Save the client secrets:

   .. code-block:: bash

       mkdir -p secrets/vms/hub secrets/vms/app
       printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/hub/tailscale.env
       printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/app/tailscale.env


``secrets/`` is gitignored. The secrets stay on this machine.

From this directory, install the pinned CLI:

.. code-block:: bash

    python3.12 -m venv .venv
    .venv/bin/pip install -r requirements.txt


3. Create the VMs
-----------------


Create the core first, then the app guest:

.. code-block:: bash

    .venv/bin/vmboot host create hub
    .venv/bin/vmboot host create app


Each sidecar uses its OAuth client to mint a tagged auth key and registers that guest as a tailnet device. vmboot writes the Komodo admin password into ``secrets/vms/hub/komodo.env``. Because ``app`` can take stacks, create registers the notes stack on ``multi-app`` and deploys it there.

``vmboot host render`` writes ``vm/machines/<name>/profile.json`` with absolute paths from this checkout. Those files are generated and gitignored.

4. Use the server
-----------------


Open:

- ``https://multi-app.<tailnet>.ts.net/notes/``
- ``https://multi-hub.<tailnet>.ts.net/``
- ``https://multi-hub.<tailnet>.ts.net/dozzle``

Add a note on ``/notes/``. Sign in to Komodo as ``admin`` with ``KOMODO_INIT_ADMIN_PASSWORD`` from ``secrets/vms/hub/komodo.env``. Run **notes-status** if you want the same health check from Komodo. Dozzle on the hub shows the app guest logs.

5. Operate
----------


Stop and start the app VM:

.. code-block:: bash

    .venv/bin/vmboot host stop app
    .venv/bin/vmboot host start app


A stop and start keeps the same disk and the same Tailscale identity. The note you added is still there.

Delete the VMs when you are finished:

.. code-block:: bash

    .venv/bin/vmboot host delete app
    .venv/bin/vmboot host delete hub


How it works
------------


Tailscale is the private door. The hub Caddy name serves Komodo and Dozzle. The app Caddy name serves notes. Komodo on the hub deploys the notes stack onto ``multi-app``. SQLite lives on the ``notes-data`` volume on that guest.

+-----------------------------------+----------------------------------------------------------------------------------------------------------------------------------+
| What happened                     | What survives                                                                                                                    |
+===================================+==================================================================================================================================+
| The notes container is recreated  | The ``notes-data`` volume on ``multi-app``.                                                                                      |
+-----------------------------------+----------------------------------------------------------------------------------------------------------------------------------+
| A VM stops and starts             | Same disk, same identity, same SQLite volume.                                                                                    |
+-----------------------------------+----------------------------------------------------------------------------------------------------------------------------------+
| A VM is deleted and created again | A new Tailscale device. vmboot removes the old device first, so the hostname stays. The notes volume is gone with ``multi-app``. |
+-----------------------------------+----------------------------------------------------------------------------------------------------------------------------------+


Make it yours
-------------


Swap ``vm/guest/stacks/notes/`` for your own Compose service, keep the app Caddy route, and add Komodo actions in ``vm/komodo/actions.json``. A third VM is another ``[[vms]]`` block.

Limits
------


This lab is one host and two VMs. vmboot will not place those VMs in a cloud account.
