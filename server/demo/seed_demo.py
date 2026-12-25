#!/usr/bin/env python3
"""Create demo cybersnips in ChirpStack so that the apps and the dashboard can be tested.

Creates (or reuses) one tenant, one application and one device profile and adds 50 demo
devices to it. The devices exist only as records: they never join, so they have no battery
voltage and no last contact. Level, group and position are stored as device tags.

Run on the server:
    /opt/cybersnip/venv/bin/python seed_demo.py            # create
    /opt/cybersnip/venv/bin/python seed_demo.py --remove   # delete the demo devices again

The API key is read from the file named in CHIRPSTACK_API_KEY_FILE
(default /root/.chirpstack-api-key).
"""
import os
import secrets
import sys

import grpc
from chirpstack_api import api
from chirpstack_api import common

SERVER = os.environ.get("CHIRPSTACK_SERVER", "127.0.0.1:8080")
KEY_FILE = os.environ.get("CHIRPSTACK_API_KEY_FILE", "/root/.chirpstack-api-key")

TENANT = "cybersnip demo"
APPLICATION = "cybersnip"
PROFILE = "cybersnip Wio-E5 (class A, EU868)"
HEARTBEAT_S = 5 * 60           # HEARTBEAT_MIN in firmware/include/config.h
DEV_EUI_PREFIX = "de4d4f00000000"   # locally administered, demo only; last byte counts up

# Three levels (the three pages of the app), eight groups each (the eight small switches).
# The number is how many demo devices the group gets; 0 leaves the position unused.
LEVELS = [
    ("Hotel Seeblick", [("Reception", 3), ("Offices", 4), ("Servers", 2), ("Guest Wi-Fi", 4),
                        ("Rooms", 3), ("Kitchen", 1), ("Building", 2), ("Conference", 2)]),
    ("Hotel Altstadt", [("Reception", 2), ("Offices", 3), ("Servers", 2), ("Guest Wi-Fi", 4),
                        ("Rooms", 3), ("Kitchen", 1), ("Building", 2), ("Conference", 0)]),
    ("Hotel Bergland", [("Reception", 2), ("Offices", 2), ("Servers", 1), ("Guest Wi-Fi", 3),
                        ("Rooms", 2), ("Kitchen", 0), ("Building", 2), ("Conference", 0)]),
]


def main() -> int:
    remove = "--remove" in sys.argv
    token = open(KEY_FILE).read().strip()
    auth = [("authorization", f"Bearer {token}")]
    channel = grpc.insecure_channel(SERVER)

    tenants = api.TenantServiceStub(channel)
    apps = api.ApplicationServiceStub(channel)
    profiles = api.DeviceProfileServiceStub(channel)
    devices = api.DeviceServiceStub(channel)

    # tenant
    found = tenants.List(api.ListTenantsRequest(limit=100, search=TENANT), metadata=auth).result
    tenant_id = next((t.id for t in found if t.name == TENANT), None)
    if tenant_id is None:
        if remove:
            print("nothing to remove")
            return 0
        tenant_id = tenants.Create(api.CreateTenantRequest(tenant=api.Tenant(
            name=TENANT, description="Demo data for testing the apps. Safe to delete.",
            can_have_gateways=True, max_gateway_count=0, max_device_count=0)), metadata=auth).id
        print("tenant created")

    # application
    found = apps.List(api.ListApplicationsRequest(limit=100, tenant_id=tenant_id), metadata=auth).result
    app_id = next((a.id for a in found if a.name == APPLICATION), None)
    if app_id is None and not remove:
        app_id = apps.Create(api.CreateApplicationRequest(application=api.Application(
            name=APPLICATION, description="Demo cybersnips", tenant_id=tenant_id)), metadata=auth).id
        print("application created")

    # device profile
    found = profiles.List(api.ListDeviceProfilesRequest(limit=100, tenant_id=tenant_id), metadata=auth).result
    profile_id = next((p.id for p in found if p.name == PROFILE), None)
    if profile_id is None and not remove:
        profile_id = profiles.Create(api.CreateDeviceProfileRequest(device_profile=api.DeviceProfile(
            tenant_id=tenant_id, name=PROFILE,
            description="Seeed Wio-E5 with the cybersnip firmware, battery powered.",
            region=common.Region.EU868,
            mac_version=common.MacVersion.LORAWAN_1_0_4,
            reg_params_revision=common.RegParamsRevision.RP002_1_0_3,
            adr_algorithm_id="default",
            supports_otaa=True, supports_class_b=False, supports_class_c=False,
            uplink_interval=HEARTBEAT_S)), metadata=auth).id
        print("device profile created")

    if remove:
        n = 0
        for i in range(1, 256):
            try:
                devices.Delete(api.DeleteDeviceRequest(dev_eui=f"{DEV_EUI_PREFIX}{i:02x}"), metadata=auth)
                n += 1
            except grpc.RpcError as e:
                if e.code() != grpc.StatusCode.NOT_FOUND:
                    raise
        print(f"{n} demo devices removed")
        return 0

    created = existing = 0
    number = 0
    for level_no, (level_name, groups) in enumerate(LEVELS, start=1):
        for position, (group, count) in enumerate(groups, start=1):
            for k in range(1, count + 1):
                number += 1
                dev_eui = f"{DEV_EUI_PREFIX}{number:02x}"
                try:
                    devices.Get(api.GetDeviceRequest(dev_eui=dev_eui), metadata=auth)
                    existing += 1
                    continue
                except grpc.RpcError as e:
                    if e.code() != grpc.StatusCode.NOT_FOUND:
                        raise
                devices.Create(api.CreateDeviceRequest(device=api.Device(
                    dev_eui=dev_eui,
                    name=f"DEMO {level_no}-{position}-{k} {group}",
                    description=f"Demo device, {level_name}, group {group}",
                    application_id=app_id, device_profile_id=profile_id,
                    join_eui="0000000000000000",
                    tags={"demo": "true", "level": str(level_no), "level_name": level_name,
                          "group": group, "position": str(position)})), metadata=auth)
                # LoRaWAN 1.0.x: ChirpStack expects the AppKey in the nwk_key field.
                devices.CreateKeys(api.CreateDeviceKeysRequest(device_keys=api.DeviceKeys(
                    dev_eui=dev_eui, nwk_key=secrets.token_hex(16))), metadata=auth)
                created += 1
    print(f"{created} demo devices created, {existing} already there, {number} in total")
    return 0


if __name__ == "__main__":
    sys.exit(main())
