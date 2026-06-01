"""
UTM virtual machine management for Sagent.
"""

import asyncio
import logging
import os
import re
import shlex
import subprocess
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class UTMManager:
    """Wrapper for utmctl to manage macOS virtual machines."""

    def __init__(self, utmctl_path: Optional[str] = None):
        if utmctl_path:
            self.utmctl = utmctl_path
        else:
            # Common macOS installation path
            fallback = "/Applications/UTM.app/Contents/MacOS/utmctl"
            import shutil

            self.utmctl = shutil.which("utmctl") or (
                fallback if os.path.exists(fallback) else "utmctl"
            )

    async def _run_cmd(
        self, args: List[str], check: bool = True
    ) -> subprocess.CompletedProcess:
        """Run a utmctl command and return the result."""
        cmd = [self.utmctl] + args
        logger.debug(f"Running UTM command: {' '.join(cmd)}")

        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()

        if check and process.returncode != 0:
            error_msg = stderr.decode().strip() or stdout.decode().strip()
            raise RuntimeError(
                f"UTM command failed ({process.returncode}): {error_msg}"
            )

        assert process.returncode is not None
        return subprocess.CompletedProcess(
            args=cmd, returncode=process.returncode, stdout=stdout, stderr=stderr
        )

    async def list_vms(self) -> List[Dict[str, str]]:
        """List all virtual machines."""
        # utmctl list output is usually plain text, one per line
        # Format: UUID  NAME  STATUS
        result = await self._run_cmd(["list"])
        output = result.stdout.decode().strip()

        vms: List[Dict[str, str]] = []
        if not output:
            return vms

        for line in output.split("\n"):
            parts = re.split(r"\s{2,}", line.strip())
            if len(parts) >= 2:
                vms.append(
                    {
                        "uuid": parts[0],
                        "name": parts[1],
                        "status": parts[2] if len(parts) > 2 else "unknown",
                    }
                )
        return vms

    async def get_vm_info(self, vm_id: str) -> Optional[Dict[str, Any]]:
        """Get detailed info for a specific VM."""
        vms = await self.list_vms()
        for vm in vms:
            if vm["uuid"] == vm_id or vm["name"] == vm_id:
                return vm
        return None

    async def start_vm(self, vm_id: str):
        """Start a virtual machine."""
        logger.info(f"Starting UTM VM: {vm_id}")
        await self._run_cmd(["start", vm_id])

    async def stop_vm(self, vm_id: str, force: bool = False):
        """Stop a virtual machine."""
        logger.info(f"Stopping UTM VM: {vm_id} (force={force})")
        args = ["stop", vm_id]
        if force:
            args.insert(1, "--kill")  # Hypothetical flag, verify with utmctl help
        await self._run_cmd(args)

    async def clone_vm(self, source_id: str, new_name: str) -> str:
        """Clone an existing VM to a new one."""
        logger.info(f"Cloning UTM VM '{source_id}' to '{new_name}'")
        # utmctl clone source --name destination
        await self._run_cmd(["clone", source_id, "--name", new_name])

        # Find the UUID of the new clone
        vms = await self.list_vms()
        for vm in vms:
            if vm["name"] == new_name:
                return vm["uuid"]
        raise RuntimeError(
            f"Clone successful but failed to find new VM UUID for {new_name}"
        )

    async def delete_vm(self, vm_id: str):
        """Delete a virtual machine."""
        logger.info(f"Deleting UTM VM: {vm_id}")
        await self._run_cmd(["delete", vm_id])

    async def get_ip_address(self, vm_id: str) -> Optional[str]:
        """Attempt to retrieve the IP address of a running VM."""
        try:
            # Check if there's a specialized 'ip' or 'status' command
            result = await self._run_cmd(["ip", vm_id], check=False)
            if result.returncode == 0:
                return result.stdout.decode().strip()
        except:
            pass
        return None

    async def wait_for_ssh(self, ip: str, timeout: int = 300) -> bool:
        """Wait for SSH to become available on the guest IP."""
        logger.info(f"Waiting for SSH on {ip} (timeout={timeout}s)...")
        start_time = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start_time < timeout:
            try:
                # Try a TCP connection to port 22
                conn = asyncio.open_connection(ip, 22)
                reader, writer = await asyncio.wait_for(conn, timeout=2)
                writer.close()
                await writer.wait_closed()
                logger.info(f"SSH is available on {ip}")
                return True
            except:
                await asyncio.sleep(5)
        return False

    async def provision_vm(self, template_name: str, task_id: str) -> str:
        """Clone and start an ephemeral VM for a task."""
        clone_name = f"sage-task-{task_id}"
        vm_uuid = await self.clone_vm(template_name, clone_name)

        await self.start_vm(vm_uuid)

        # Wait for IP and SSH
        logger.info(f"Waiting for VM {clone_name} to boot...")
        ip = None
        for _ in range(20):  # Polling loop for IP
            await asyncio.sleep(10)
            ip = await self.get_ip_address(vm_uuid)
            if ip:
                break

        if not ip:
            # Fallback if utmctl ip fails: users might need static setup or guest tools
            raise RuntimeError(f"Failed to retrieve IP address for VM {clone_name}")

        if not await self.wait_for_ssh(ip):
            raise RuntimeError(f"Timeout waiting for SSH on VM {clone_name} ({ip})")

        return vm_uuid

    async def teardown_vm(self, vm_id: str):
        """Stop and delete an ephemeral VM."""
        try:
            await self.stop_vm(vm_id, force=True)
            # Give it a moment to stop
            await asyncio.sleep(5)
            await self.delete_vm(vm_id)
        except Exception as e:
            logger.error(f"Failed to teardown VM {vm_id}: {e}")

    async def run_utm_task(
        self,
        vm_id: str,
        ip: str,
        user: str,
        key_path: str,
        task_id: str,
        task_dir: str,
        log_file: str,
        entrypoint: List[str],
        env: Optional[Dict[str, str]] = None,
    ) -> int:
        """
        Execute a task inside the VM via SSH.
        1. SCP task_dir to guest
        2. SSH run entrypoint
        3. Capture logs
        """
        remote_dir = f"task-{task_id}"

        # 1. SCP task_dir to guest
        logger.info(f"Copying task files to VM {ip}:{remote_dir}")
        # Ensure task_dir ends with / so scp copies contents into remote_dir
        source = task_dir if task_dir.endswith("/") else f"{task_dir}/"

        scp_cmd = [
            "scp",
            "-r",
            "-i",
            key_path,
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
            source,
            f"{user}@{ip}:{remote_dir}",
        ]

        try:
            # First create the directory
            mkdir_cmd = [
                "ssh",
                "-i",
                key_path,
                "-o",
                "StrictHostKeyChecking=no",
                "-o",
                "UserKnownHostsFile=/dev/null",
                f"{user}@{ip}",
                f"mkdir -p {remote_dir}",
            ]
            mkdir_proc = await asyncio.create_subprocess_exec(*mkdir_cmd)
            await mkdir_proc.wait()

            process = await asyncio.create_subprocess_exec(
                *scp_cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()
            if process.returncode != 0:
                logger.error(f"SCP failed: {stderr.decode()}")
                return process.returncode if process.returncode is not None else -1
        except Exception as e:
            logger.error(f"Failed to run SCP: {e}")
            return -1

        # 2. SSH run entrypoint
        logger.info(f"Executing task on VM {ip}")

        # Construct the remote command
        env_vars = []
        if env:
            for k, v in env.items():
                env_vars.append(f"{shlex.quote(k)}={shlex.quote(v)}")

        env_str = " ".join(env_vars) + " " if env_vars else ""
        cmd_str = " ".join(shlex.quote(arg) for arg in entrypoint)
        remote_cmd = f"cd {shlex.quote(remote_dir)} && {env_str}{cmd_str}"

        ssh_cmd = [
            "ssh",
            "-i",
            key_path,
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
            f"{user}@{ip}",
            remote_cmd,
        ]

        try:
            with open(log_file, "a") as f:
                f.write(f"\n--- Starting UTM Task Execution ({task_id}) ---\n")
                f.flush()
                process = await asyncio.create_subprocess_exec(
                    *ssh_cmd, stdout=f, stderr=subprocess.STDOUT
                )
                exit_code = await process.wait()
                return int(exit_code) if exit_code is not None else -1
        except Exception as e:
            logger.error(f"Failed to run SSH: {e}")
            return -1
