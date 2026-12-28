Private Registry
================


A notes server whose image comes from a registry VM in this lab. The lab publishes its own wheel and image. vmboot stays on the public image, so this checkout does not need a sibling repo.

This example boots **two** VMs: ``registry-registry`` and ``registry-app``. Each guest has its own Tailscale tag and OAuth client. There is no Komodo core.

.. code-block:: text

    laptop on the tailnet
            |
            | HTTPS
            +-- registry-registry  -> image registry, Python index
            |
            +-- registry-app       -> Caddy / -> notes
                                          ^
                                          |
                             notes:latest pulled from the registry


What you get
------------


Open ``https://registry-app.<tailnet>.ts.net/``.

- Add a note, edit it, and delete it.
- Notes stay in SQLite on the ``notes-data`` volume on ``registry-app``.
- The notes image is ``{registry}/{namespace}/notes:latest`` from this lab.

What you need
-------------


- `Vagrant <https://developer.hashicorp.com/vagrant/install>`_
- Python 3.12 or newer
- Docker on this computer, for the image publish
- `uv <https://docs.astral.sh/uv/>`_ on this computer, for the wheel publish
- A Tailscale account
- macOS: ``brew install qemu`` and ``vagrant plugin install vagrant-qemu --plugin-version 0.8.0``
- Linux: ``sudo apt-get install -y qemu-system-x86 libvirt-daemon-system libvirt-clients``, membership in the ``libvirt`` group, and ``vagrant plugin install vagrant-libvirt --plugin-version 0.12.2``

The CLI, guest image, and box are pinned to ``0.0.20261228160637``. Guests pull ``pyt3r/vmboot:0.0.20261228160637``. This lab does not publish vmboot.

1. Define the lab
-----------------


The inventory is the lab. The other files are the package, the image, and the notes stack.

+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Idea      | File                                                                                                                                                               |
+===========+====================================================================================================================================================================+
| Machines  | ``vm/inventory.toml`` names ``registry`` then ``app``, with ``registry_vm = "registry"`` and no ``core_vm``. Hostnames ``registry-registry`` and ``registry-app``. |
+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Network   | The same inventory holds ``tailnet`` and ``name_prefix``. Registry URLs and ``STRATUM_REGISTRY`` come from that tailnet name.                                      |
+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Artifacts | ``[[python]]`` is ``packages/notes``. ``[[images]]`` is ``web/notes``. The image installs that wheel.                                                              |
+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Services  | ``vm/guest/stacks/notes/compose.yaml`` pulls ``${STRATUM_IMAGE_NOTES}``. Caddy on ``registry-app`` serves the app.                                                 |
+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+


Set ``tailnet`` in ``vm/inventory.toml`` to your Tailscale tailnet name. It looks like ``tailxxxxxxx`` or ``example.ts.net`` without the ``.ts.net`` suffix. The inventory URLs still say ``replace-with-tailnet``; they are labels, and the guest hostname comes from ``name_prefix`` and the VM name.

On Linux, also set ``hosts.local.platform`` to ``"linux"``.

2. Connect
----------


Each guest takes a Tailscale **OAuth client secret**.

#. Sign up at `tailscale.com <https://tailscale.com>`_ and install Tailscale on the computer that will run the VMs. Sign in. Enable MagicDNS and HTTPS certificates.
#. In Access controls, add both guest tags to ``tagOwners``:

   .. code-block:: json

       "tagOwners": {
         "tag:registry-registry": ["autogroup:admin"],
         "tag:registry-app": ["autogroup:admin"]
       }


#. Open Settings > Trust credentials and create two OAuth clients. Each client has **Devices > Core: write** and **Keys > Auth Keys: write**, limited to that guest's tag.
#. Save the client secrets:

   .. code-block:: bash

       mkdir -p secrets/vms/registry secrets/vms/app
       printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/registry/tailscale.env
       printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/app/tailscale.env


``secrets/`` is gitignored. The secrets stay on this machine.

From this directory, install the pinned CLI:

.. code-block:: bash

    python3.12 -m venv .venv
    .venv/bin/pip install -r requirements.txt


3. Create the registry
----------------------


.. code-block:: bash

    .venv/bin/vmboot host create registry


The sidecar registers ``registry-registry``. Guest update starts the image registry and the Python index. Open ``https://registry-registry.<tailnet>.ts.net/`` to see the registry home page.

4. Publish the wheel and the image
----------------------------------


.. code-block:: bash

    .venv/bin/vmboot host publish python
    .venv/bin/vmboot host publish image


Publish python builds the notes wheel and copies it onto the registry. Publish image builds ``web/notes/Dockerfile`` with ``PACKAGE_INDEX_URL``, ``PACKAGE_VERSION``, and ``IMAGE_VERSION``, then pushes ``{registry}/registry/notes`` as the stamped tag and ``:latest``. Host Docker is required for that image publish. The Dockerfile installs the wheel from ``https://registry-registry.<tailnet>.ts.net/pypi/simple/``.

5. Create the app
-----------------


.. code-block:: bash

    .venv/bin/vmboot host create app


The guest pulls ``registry-registry.<tailnet>.ts.net/registry/notes:latest``. Because this lab has no ``core_vm``, create starts the listed stack on ``app`` itself. Caddy on that guest serves the app. The compose file does not bind-mount the app source.

6. Use the server
-----------------


Open:

- ``https://registry-app.<tailnet>.ts.net/``
- ``https://registry-registry.<tailnet>.ts.net/``

Add a note on the app. The registry home page lists the published image.

7. Operate
----------


Stop and start the app VM:

.. code-block:: bash

    .venv/bin/vmboot host stop app
    .venv/bin/vmboot host start app


A stop and start keeps the same disk and the same Tailscale identity. The note you added is still there.

Delete the VMs when you are finished:

.. code-block:: bash

    .venv/bin/vmboot host delete app
    .venv/bin/vmboot host delete registry


How it works
------------


Tailscale is the private door. The registry guest serves ``/v2/`` and ``/pypi/``. Render writes ``STRATUM_REGISTRY`` and ``STRATUM_IMAGE_NOTES`` from the tailnet name. The app compose file pulls that image. Caddy on the unmanaged app guest serves notes at ``/``.

+-----------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| What happened                     | What survives                                                                                                                                                                                                                  |
+===================================+================================================================================================================================================================================================================================+
| The notes container is recreated  | The ``notes-data`` volume on ``registry-app``.                                                                                                                                                                                 |
+-----------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| A VM stops and starts             | Same disk, same identity, same SQLite volume.                                                                                                                                                                                  |
+-----------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| A VM is deleted and created again | A new Tailscale device. vmboot removes the old device first, so the hostname stays. The notes volume is gone with ``registry-app``. Registry stores are snapshotted under ``build/registry/`` when the registry VM is deleted. |
+-----------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+


Make it yours
-------------


Change ``packages/notes`` and ``web/notes``, publish again, then recreate the notes container on ``registry-app``. A hub VM is a later lab. This pass keeps the registry and the app.

Limits
------


This lab is one host and two VMs. vmboot will not place those VMs in a cloud account. CI renders this inventory and can import the package. It does not start the registry or publish.

The pinned CLI looks for a wheel filename that contains the stamped ``.dev`` version. Hatchling writes that version as ``.dev0``, so ``vmboot host publish python`` currently fails on this pin. Image publish needs that wheel on the registry first.
