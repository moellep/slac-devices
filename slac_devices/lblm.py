from datetime import datetime
from pydantic import (
    BaseModel,
    SerializeAsAny,
    field_validator,
    conint,
    ValidationError,
)
from typing import (
    Dict,
    List,
    Optional,
    Union,
)
from slac_devices.device import (
    Device,
    ControlInformation,
    Metadata,
    PVSet,
)
from slac_devices.pv import PV

EPICS_ERROR_MESSAGE = "Unable to connect to EPICS."


class BooleanModel(BaseModel):
    value: bool


class FloatModel(BaseModel):
    value: float


class IntegerModel(BaseModel):
    value: conint(strict=True)


class LBLMPVSet(PVSet):
    gated_integral: Optional[PV] = None
    i0_loss: Optional[PV] = None
    gain: PV
    bypass: PV

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class LBLMControlInformation(ControlInformation):
    PVs: SerializeAsAny[LBLMPVSet]
    _ctrl_options: SerializeAsAny[Optional[Dict[str, int]]] = dict()

    def __init__(self, *args, **kwargs):
        super(LBLMControlInformation, self).__init__(*args, **kwargs)


class LBLMMetadata(Metadata):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class LBLM(Device):
    controls_information: SerializeAsAny[LBLMControlInformation]
    metadata: SerializeAsAny[LBLMMetadata]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def fast_buffer(self, buffer, **kwargs):
        """Retrieve fast signal data from timing buffer"""
        # buffer is a slac_timing.Buffer
        return buffer.get(f"{self.controls_information.control_name}:FAST", **kwargs)

    @property
    def i0_loss(self):
        """Get I0 Loss value"""
        pv = self.controls_information.PVs.i0_loss
        if pv is None:
            return None
        return pv.get()

    @property
    def gated_integral(self):
        """Get Gated Integral value"""
        pv = self.controls_information.PVs.gated_integral
        if pv is None:
            return None
        return pv.get()

    @property
    def gain(self):
        """Get gain value"""
        return self.controls_information.PVs.gain.get()

    @gain.setter
    def gain(self, val: float) -> None:
        try:
            FloatModel(value=val)
            self.controls_information.PVs.gain.put(value=val)
        except ValidationError as e:
            print("Gain must be a float:", e)

    @property
    def bypass(self):
        """Get bypass state"""
        return self.controls_information.PVs.bypass.get()

    @bypass.setter
    def bypass(self, val: bool) -> None:
        try:
            BooleanModel(value=val)
            self.controls_information.PVs.bypass.put(value=val)
        except ValidationError as e:
            print("Bypass must be a boolean:", e)

    def i0_loss_buffer(self, buffer, **kwargs):
        """Retrieve I0 Loss data from timing buffer"""
        # buffer is a slac_timing.Buffer
        pv = self.controls_information.PVs.i0_loss
        if pv is None:
            raise ValueError("i0_loss PV is not configured for this LBLM")
        return buffer.get(pv.pvname, **kwargs)

    def gated_integral_buffer(self, buffer, **kwargs):
        """Get Gated Integral data from timing buffer"""
        # buffer is a slac_timing.Buffer
        pv = self.controls_information.PVs.gated_integral
        if pv is None:
            raise ValueError("gated_integral PV is not configured for this LBLM")
        return buffer.get(pv.pvname, **kwargs)


class LBLMCollection(BaseModel):
    lblms: Dict[str, SerializeAsAny[LBLM]]

    @field_validator("lblms", mode="before")
    def validate_lblms(cls, v) -> Dict[str, LBLM]:
        for name, lblm in v.items():
            if isinstance(lblm, LBLM):
                continue
            lblm = dict(lblm)
            lblm.update({"name": name})
            v.update({name: lblm})
        return v

    # TODO: can the next two functions get moved out?
    def seconds_since(self, time_to_check: datetime) -> int:
        if not isinstance(time_to_check, datetime):
            raise TypeError("Please provide a datetime object for comparison.")
        return (datetime.now() - time_to_check).seconds

    def _make_lblm_names_list_from_args(
        self, args: Union[str, List[str], None]
    ) -> List[str]:
        lblm_names = args
        if lblm_names:
            if isinstance(lblm_names, str):
                lblm_names = [args]
        else:
            lblm_names = list(self.lblms.keys())
        return lblm_names
