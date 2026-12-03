from typing import Dict

from pydantic import BaseModel, SerializeAsAny, field_validator

from slac_devices.device import Device, PVSet, ControlInformation, Metadata
from slac_devices.pv import PV


class ToroidPVSet(PVSet):
    tmit: PV

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class ToroidControlInformation(ControlInformation):
    PVs: SerializeAsAny[ToroidPVSet]

    def __init__(self, *args, **kwargs):
        super(ToroidControlInformation, self).__init__(*args, **kwargs)


class ToroidMetadata(Metadata):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class Toroid(Device):
    controls_information: SerializeAsAny[ToroidControlInformation]
    metadata: SerializeAsAny[ToroidMetadata]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    @property
    def tmit(self):
        """Get current TMIT value."""
        return self.controls_information.PVs.tmit.get()

    def tmit_buffer(self, buffer, **kwargs):
        """Retrieve per-pulse TMIT data from timing buffer."""
        # buffer is a slac_timing.Buffer
        return buffer.get(f"{self.controls_information.control_name}:TMIT", **kwargs)


class ToroidCollection(BaseModel):
    toroids: Dict[str, SerializeAsAny[Toroid]]

    @field_validator("toroids", mode="before")
    def validate_toroids(cls, v) -> Dict[str, Toroid]:
        for name, toroid in v.items():
            if isinstance(toroid, Toroid):
                continue
            toroid = dict(toroid)
            toroid.update({"name": name})
            v.update({name: toroid})
        return v
