Recovery
========


A notes server that is built to be broken. The notes process can crash, the VM can stop, and the VM can be deleted. The drill shows what survives each of those.

This example boots **one** VM, ``recover-hub``. The app does not get its own tailnet device.

.. code-block:: text

    laptop on the tailnet
            |
            | HTTPS
            v
       recover-hub
            |
            +-- Caddy /notes/  -> notes
            +-- Caddy /        -> Komodo
            +-- Caddy /dozzle  -> Dozzle
            +-- Komodo         -> Periphery -> notes stack


What you get
------------


Open ``https://recover-hub.<tailnet>.ts.net/notes/``.

- Add a note, edit it, and delete it.
- Notes stay in SQLite on the ``notes-data`` volume.
- ``/notes/crash`` exits the notes process. Docker restarts the container.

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


The inventory is the lab. The other files are the notes server and the recovery drill.

+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Idea       | File                                                                                                                             |
+============+==================================================================================================================================+
| Machine    | ``vm/inventory.toml`` names one VM, ``hub``, with ``core_vm = "hub"``. Hostname ``recover-hub``.                                 |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Network    | The same inventory holds ``tailnet`` and ``name_prefix``. The guest joins as ``recover-hub`` with tag ``tag:recover-hub``.       |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Services   | ``vm/guest/stacks/notes/`` is the Compose stack. ``vm/guest/docker-admin/routes.Caddyfile`` puts ``/notes/`` in front of Komodo. |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Operations | ``vm/komodo/actions.json`` adds ``notes-status``, ``notes-crash``, and ``notes-recovery-drill``.                                 |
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
         "tag:recover-hub": ["autogroup:admin"]
       }


#. Open Settings > Trust credentials and create an OAuth client with **Devices > Core: write** and **Keys > Auth Keys: write**, limited to ``tag:recover-hub``.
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

    .venv/bin/vmboot host render
    .venv/bin/vmboot host create hub


Render merges the lab Komodo actions into the guest tree.

The sidecar uses the OAuth client to mint a tagged auth key, registers ``recover-hub`` as a tailnet device, and stores that identity in a Docker volume. Later starts reuse the volume. vmboot writes the Komodo admin password into ``secrets/vms/hub/komodo.env``. Because this lab has no other stack server, create also registers the notes stack on ``recover-hub`` and deploys it.

``vmboot host render`` writes ``vm/machines/hub/profile.json`` with absolute paths from this checkout. That file is generated and gitignored.

4. Use the server
-----------------


Open:

- ``https://recover-hub.<tailnet>.ts.net/notes/``
- ``https://recover-hub.<tailnet>.ts.net/``
- ``https://recover-hub.<tailnet>.ts.net/dozzle``

Add a note on ``/notes/``. Sign in to Komodo as ``admin`` with ``KOMODO_INIT_ADMIN_PASSWORD`` from ``secrets/vms/hub/komodo.env``. Run **notes-status** if you want the same health check from Komodo.

5. Recovery drill
-----------------


The drill is the lab.

#. Add a note on ``/notes/``.
#. Crash the notes process. Open ``/notes/crash``, or run **notes-crash** in Komodo. Docker restarts the container. Reload ``/notes/``. The note is still there. Tailscale is not involved: the crash stayed inside the notes container, and the ``notes-data`` volume kept SQLite.
#. Stop and start the VM:

   .. code-block:: bash

       .venv/bin/vmboot host stop hub
       .venv/bin/vmboot host start hub


The same disk, the same Tailscale identity, and the same note come back.

#. Delete the VM and create it again:

   .. code-block:: bash

       .venv/bin/vmboot host delete hub
       .venv/bin/vmboot host create hub


The notes volume is gone with the VM. vmboot removes the old Tailscale device and reuses the hostname ``recover-hub``. Add a new note if you want to keep using the lab.

Komodo **notes-recovery-drill** records the Tailscale device id and the note ids, crashes notes, waits until the container is healthy, and checks that the note ids and the device id are unchanged.

6. Operate
----------


Delete the VM when you are finished:

.. code-block:: bash

    .venv/bin/vmboot host delete hub


How it works
------------


Tailscale is the private door. Caddy splits one HTTPS name into notes, Komodo, and Dozzle. Komodo deploys the notes stack onto this guest's Periphery. SQLite lives on the ``notes-data`` volume, so a process crash and a container restart keep the notes.

+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+
| What happened                       | What survives                                                                                                                             |
+=====================================+===========================================================================================================================================+
| The notes process crashes           | Docker restarts the container. The ``notes-data`` volume keeps the note. Tailscale is not involved.                                       |
+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+
| The notes container is recreated    | The ``notes-data`` volume.                                                                                                                |
+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+
| The Tailscale container restarts    | It reuses the saved identity. ``netns-watch`` restarts the containers that share its network.                                             |
+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+
| The VM stops and starts             | Same disk, same identity, same SQLite volume.                                                                                             |
+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+
| The VM is deleted and created again | A new Tailscale device. vmboot removes the old device first, so the hostname stays ``recover-hub``. The notes volume is gone with the VM. |
+-------------------------------------+-------------------------------------------------------------------------------------------------------------------------------------------+


Make it yours
-------------


Swap ``vm/guest/stacks/notes/`` for your own Compose service, keep the Caddy route, and keep a named volume if the data should survive a crash. Example ``06`` is the house dashboard. The recovery drill stays here.

Limits
------


This lab is one host and one VM. Komodo, Caddy, and the app share one Tailscale sidecar, so every path on ``recover-hub.<tailnet>.ts.net`` is the same device. vmboot will not place that VM in a cloud account.
