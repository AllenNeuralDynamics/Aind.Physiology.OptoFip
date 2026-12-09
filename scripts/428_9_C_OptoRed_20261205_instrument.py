"""FIP ophys instrument 428_9_C_OptoRed_20261205 (modified from examples/fip_ophys_instrument.py)

2026-12-06: mouse platform Disc -> Tube (as in dynamic foraging rigs), added Teensy,
fixed device names in the (unused) connections list.
2026-12-09: bundle patch cord listed as its four branches "Patch Cord 0".."Patch Cord 3"
(AIND FIP convention); laser fiber connects to Patch Cord 1.
"""

import argparse
from datetime import date
from decimal import Decimal

from aind_data_schema_models.modalities import Modality
from aind_data_schema_models.units import FrequencyUnit, SizeUnit

import aind_data_schema.components.devices as d
import aind_data_schema.core.instrument as r
from aind_data_schema.components.connections import Connection
from aind_data_schema.components.identifiers import Software
from aind_data_schema.components.coordinates import CoordinateSystemLibrary
from aind_data_schema_models.coordinates import AnatomicalRelative
from aind_data_schema.components.devices import Computer

bonsai_software = Software(name="Bonsai", version="2.5")

computer = Computer(
    name="DT902213",
)

camera_assembly_1 = d.CameraAssembly(
    name="BehaviorVideography_FaceSide",
    target=d.CameraTarget.FACE,
    relative_position=[AnatomicalRelative.RIGHT],
    camera=d.Camera(
        name="Side face camera",
        serial_number="23347793",
        detector_type="Camera",
        manufacturer=d.Organization.FLIR,
        model="BFS-U3-04S2M",
        data_interface="USB",
        frame_rate=120,
        frame_rate_unit=FrequencyUnit.HZ,
        sensor_width=720,
        sensor_height=540,
        chroma="Monochrome",
        cooling="Air",
        bin_mode="Additive",
        recording_software=bonsai_software,
    ),
    lens=d.Lens(
        name="Behavior Video Lens Face Side",
        model="CF16ZA-1S",
        manufacturer=d.Organization.FUJINON,
        notes="Focal length 16 mm",
    ),
)

camera_assembly_2 = d.CameraAssembly(
    name="BehaviorVideography_FaceBottom",
    target=d.CameraTarget.FACE,
    relative_position=[AnatomicalRelative.ANTERIOR, AnatomicalRelative.INFERIOR, AnatomicalRelative.RIGHT],
    camera=d.Camera(
        name="Bottom face Camera",
        serial_number="23350942",
        detector_type="Camera",
        manufacturer=d.Organization.FLIR,
        model="BFS-U3-04S2M",
        data_interface="USB",
        frame_rate=120,
        frame_rate_unit=FrequencyUnit.HZ,
        sensor_width=720,
        sensor_height=540,
        chroma="Monochrome",
        cooling="Air",
        bin_mode="Additive",
        recording_software=bonsai_software,
    ),
    lens=d.Lens(
        name="Behavior Video Lens Bottom of face",
        model="LM25HC",
        manufacturer=d.Organization.KOWA,
        notes="Focal length 25 mm",
    ),
)

# One Doric bundle-branching patch cord (BBP(4)) with four branches. Each branch is listed as its
# own patch cord so that acquisition metadata follows the AIND FIP convention: one PatchCordConfig
# per "Patch Cord i" with channels "Fiber_i_<Color>". Branch i is imaged as ROI i on the FIP camera.
patch_cords = [
    d.FiberPatchCord(
        name=f"Patch Cord {i}",
        manufacturer=d.Organization.DORIC,
        model="BBP(4)_200/220/900-0.37_Custom_FCM-4xMF1.25",
        core_diameter=200,
        numerical_aperture=0.37,
        notes=f"Branch {i} of the Doric bundle-branching patch cord BBP(4); imaged as ROI {i} on the FIP camera",
    )
    for i in range(4)
]

light_source_1 = d.LightEmittingDiode(
    name="565nm LED",
    manufacturer=d.Organization.THORLABS,
    model="M565F3",
    wavelength=565,
)

light_source_2 = d.LightEmittingDiode(
    name="415nm LED",
    manufacturer=d.Organization.THORLABS,
    model="M415F3",
    wavelength=415,
)

light_source_3 = d.Laser(
    name="473nm Laser",
    manufacturer=d.Organization.OXXIUS,
    model="LBX-473-1000-HPE-PPA",
    wavelength=473,
    coupling="Multi-mode fiber",
)

laser_fiber = d.FiberPatchCord(
    name="473nm Laser fiber",
    manufacturer=d.Organization.OXXIUS,
    model="FC-MM-R50",
    notes="Multimode fiber from the 473nm laser head; output goes to Patch Cord 1 (branch 1 of the bundle patch cord)",
    core_diameter=50,
    numerical_aperture=0.22,
)

detector_1 = d.Detector(
    name="Red CMOS",
    serial_number="23280531",
    manufacturer=d.Organization.FLIR,
    model="BFS-U3-20S40M",
    detector_type="Camera",
    data_interface="USB",
    cooling="Air",
    immersion="air",
    bin_width=4,
    bin_height=4,
    bin_mode="Additive",
    crop_offset_x=0,
    crop_offset_y=0,
    crop_width=200,
    crop_height=200,
    gain=2,
    chroma="Monochrome",
    bit_depth=16,
)

objective = d.Objective(
    name="Objective",
    manufacturer=d.Organization.NIKON,
    model="N20X-PF",
    notes="Nikon CFI Plan Fluor 20X (Thorlabs part N20X-PF)",
    numerical_aperture=0.50,
    magnification=20,
    immersion="air",
)

filter_1 = d.Filter(
    name="Collection filter",
    manufacturer=d.Organization.SEMROCK,
    model="FF01-630/69-25",
    filter_type="Band pass",
    center_wavelength=630,
)

filter_4 = d.Filter(
    name="Main dichroic",
    manufacturer=d.Organization.SEMROCK,
    model="FF493/574-Di01-25x36",
    notes="BrightLine dual-edge standard epi-fluorescence dichroic beamsplitter",
    filter_type="Multiband",
    center_wavelength=[493, 574],
)

filter_5 = d.Filter(
    name="Excitation filter 410nm",
    manufacturer=d.Organization.THORLABS,
    model="FB410-10",
    filter_type="Band pass",
    center_wavelength=410,
)

filter_7 = d.Filter(
    name="Excitation filter 560nm",
    manufacturer=d.Organization.THORLABS,
    model="FB560-10",
    filter_type="Band pass",
    center_wavelength=560,
)

filter_8 = d.Filter(
    name="450 Dichroic Longpass Filter",
    manufacturer=d.Organization.EDMUND_OPTICS,
    model="#69-898",
    filter_type="Dichroic",
    cut_off_wavelength=450,
)

filter_9 = d.Filter(
    name="500 Dichroic Longpass Filter",
    manufacturer=d.Organization.EDMUND_OPTICS,
    model="#69-899",
    filter_type="Dichroic",
    cut_off_wavelength=500,
)

lens = d.Lens(
    name="Image focusing lens",
    manufacturer=d.Organization.COMPUTAR,
    model="M5018-MP2",
    notes="50 mm C-mount lens",
)

daq = d.HarpDevice(
    name="Harp Behavior",
    harp_device_type=d.HarpDeviceType.BEHAVIOR,
    is_clock_generator=False,
    channels=[
        d.DAQChannel(channel_name="DO0", channel_type="Digital Output"),
        d.DAQChannel(channel_name="DO1", channel_type="Digital Output"),
        d.DAQChannel(channel_name="DI0", channel_type="Digital Input"),
        d.DAQChannel(channel_name="DI1", channel_type="Digital Input"),
        d.DAQChannel(channel_name="DI3", channel_type="Digital Input"),
    ],
)
connections = [
    Connection(
        source_device="Harp Behavior",
        source_port="DO0",
        target_device="Solenoid Left",
    ),
    Connection(
        source_device="Harp Behavior",
        source_port="DO1",
        target_device="Solenoid Right",
    ),
    Connection(
        source_device="Lick-o-meter Left",
        target_device="Harp Behavior",
        target_port="DI0",
    ),
    Connection(
        source_device="Lick-o-meter Right",
        target_device="Harp Behavior",
        target_port="DI1",
    ),
    Connection(
        source_device="Photometry Clock",
        target_device="Harp Behavior",
        target_port="DI3",
    ),
    Connection(
        source_device="Side face camera",
        target_device="DT902213",
    ),
    Connection(
        source_device="Bottom face Camera",
        target_device="DT902213",
    ),
    Connection(
        source_device="Harp Behavior",
        target_device="DT902213",
    ),
]

optical_connections = [
    Connection(
        source_device="473nm Laser",
        target_device="473nm Laser fiber",
    ),
    Connection(
        source_device="473nm Laser fiber",
        target_device="Patch Cord 1",
    ),
]

mouse_platform = d.Tube(
    name="mouse_tube_foraging",  # same name as AIND dynamic foraging rigs
    manufacturer=d.Organization.CUSTOM,
    diameter=Decimal("3.0"),
    diameter_unit=SizeUnit.CM,
)

stimulus_device = d.LickSpoutAssembly(
    name="Lick spout assembly",
    lick_spouts=[
        d.LickSpout(
            name="Left spout",
            spout_diameter=1.2,
            solenoid_valve=d.Device(name="Solenoid Left"),
            lick_sensor=d.Device(
                name="Lick-o-meter Left",
            ),
        ),
        d.LickSpout(
            name="Right spout",
            spout_diameter=1.2,
            solenoid_valve=d.Device(name="Solenoid Right"),
            lick_sensor=d.Device(
                name="Lick-o-meter Right",
            ),
        ),
    ],
)

additional_device = d.Device(name="Photometry Clock")

teensy = d.Device(
    name="Teensy",
    manufacturer=d.Organization.OTHER,
    model="Teensy 4.1",
    notes=(
        "PJRC Teensy 4.1 (https://www.pjrc.com/store/teensy41.html). "
        "Receives mode commands from the acquisition GUI over USB serial and returns a serial log"
    ),
)

instrument = r.Instrument(
    location="428",
    instrument_id="428_9_C_OptoRed_20261205",
    modification_date=date(2026, 12, 9),
    modalities=[Modality.FIB],
    coordinate_system=CoordinateSystemLibrary.BREGMA_ARI,
    components=[
        camera_assembly_1,
        camera_assembly_2,
        *patch_cords,
        light_source_1,
        light_source_2,
        light_source_3,
        laser_fiber,
        detector_1,
        objective,
        filter_1,
        filter_4,
        filter_5,
        filter_7,
        filter_8,
        filter_9,
        lens,
        daq,
        stimulus_device,
        additional_device,
        mouse_platform,
        teensy,
        computer,
    ],
    connections=optical_connections,
)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=None, help="Output directory for generated JSON file")
    args = parser.parse_args()

    serialized = instrument.model_dump_json()
    deserialized = r.Instrument.model_validate_json(serialized)
    deserialized.write_standard_file(prefix="428_9_C_OptoRed_20261205", output_directory=args.output_dir)
