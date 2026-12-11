from aiidalab_qe.common.panel import ResultsModel
from aiida.common.extendeddicts import AttributeDict
import traitlets as tl
from aiida import orm

class Wannier90ResultsModel(ResultsModel):
    title = 'Wannier functions'
    identifier = 'wannier90'
    structure = tl.Instance(orm.StructureData, allow_none=True)
    bands_distance = tl.Float(allow_none=True)
    wannier_centers_spreads = tl.Dict(allow_none=True)
    omega_is = tl.List(allow_none=True)
    omega_tots = tl.List(allow_none=True)
    im_re_ratio = tl.List(allow_none=True)
    wannier90_outputs = tl.Dict(allow_none=True)
    retrieved = tl.Instance(orm.FolderData, allow_none=True)
    # Collinear spin-polarised runs have one set of Wannier90 outputs per spin channel,
    # with output namespaces ending in '_up' or '_down'; otherwise the suffix is ''.
    spin_channels = tl.List(tl.Unicode())
    spin_channel = tl.Unicode('')

    _this_process_label = 'QeAppWannier90BandsWorkChain'

    def fetch_result(self):
        outputs = self._get_child_outputs()
        self.structure = outputs.pw_bands.primitive_structure
        bands_outputs = outputs.wannier90_bands
        self.bands_distance = bands_outputs.bands_distance.value
        self.spin_channels = ['_up', '_down'] if 'wannier90_up' in bands_outputs else ['']
        self.select_spin_channel(self.spin_channels[0])

    def select_spin_channel(self, spin_channel):
        """Load the Wannier90 results of one spin channel ('', '_up' or '_down')."""
        self.spin_channel = spin_channel
        bands_outputs = self._get_child_outputs().wannier90_bands
        data = self._get_wannier90_outputs(
            bands_outputs, 'wannier90_optimal', 'wannier90'
        ).output_parameters.get_dict()
        self.wannier90_outputs = {key: data[key] for key in ['number_wfs', 'Omega_D', 'Omega_I', 'Omega_OD']}
        # Wannier centers/spreads
        self.wannier_centers_spreads = self.get_wannier_centers_spreads()
        self.omega_is, self.omega_tots = self.get_omega()
        self.retrieved = self._get_wannier90_outputs(
            bands_outputs, 'wannier90_plot', 'wannier90_optimal', 'wannier90'
        ).retrieved

    def _get_wannier90_outputs(self, bands_outputs, *names):
        """Return the outputs of the first of the given Wannier90 runs found for the current spin channel."""
        for name in names:
            if f'{name}{self.spin_channel}' in bands_outputs:
                return bands_outputs[f'{name}{self.spin_channel}']
        raise KeyError(f'None of {names} found for spin channel {self.spin_channel!r}')

    def get_omega(self):
        omega_is = []
        omega_tots = []
        bands_outputs = self._get_child_outputs().wannier90_bands
        retrieved = self._get_wannier90_outputs(bands_outputs, 'wannier90_optimal', 'wannier90').retrieved
        with retrieved.open('aiida.wout') as f:
            lines = f.readlines()
            for line in lines:
                if '  <-- DIS' in line:
                    omega_i = float(line.split()[2])
                    omega_is.append(omega_i)
                if '<-- SPRD' in line:
                    omega_tot = float(line.split('O_TOT=')[1].split('<-- SPRD')[0])
                    omega_tots.append(omega_tot)
        return omega_is, omega_tots

    def get_wannier_centers_spreads(self):
        bands_outputs = self._get_child_outputs().wannier90_bands
        outputs = self._get_wannier90_outputs(
            bands_outputs, 'wannier90_optimal', 'wannier90'
        ).output_parameters.get_dict()
        columns = [
            {'field': 'id', 'headerName': 'WF', 'editable': False},
            {'field': 'spreads_initial', 'headerName': 'Initial spread (first iteration) (Å2)', 'editable': False, 'width': 130,},
            {'field': 'spreads_final', 'headerName': 'Final spread (Å2)', 'editable': False, 'width': 130,},
            {'field': 'centers_final', 'headerName': 'Centers final (Å)', 'editable': False, 'width': 180,},
            {'field': 'centers_initial', 'headerName': 'Centers initial (Å)', 'editable': False, 'width': 180,},
        ]
        if f'wannier90_plot{self.spin_channel}' in bands_outputs:
            plot_parameters = bands_outputs[f'wannier90_plot{self.spin_channel}'].output_parameters.get_dict()
            columns.append({'field': 'im_re_ratio', 'headerName': 'Im_re_ratio', 'editable': False})
        else:
            plot_parameters = None
        centers_spreads = {'columns': columns,
                           'data': []}
        for i in range(len(outputs['wannier_functions_initial'])):
            data = {
                'id': i + 1,
                'spreads_initial': round(outputs['wannier_functions_initial'][i]['wf_spreads'], 3),
                'spreads_final': round(outputs['wannier_functions_output'][i]['wf_spreads'], 3),
                'centers_initial': '[' + ', '.join(f'{x:.4f}' for x in outputs['wannier_functions_initial'][i]['wf_centres']) + ']',
                'centers_final': '[' + ', '.join(f'{x:.4f}' for x in outputs['wannier_functions_output'][i]['wf_centres']) + ']',
            }

            centers_spreads['data'].append(data)
            if plot_parameters:
                data['im_re_ratio'] = plot_parameters['wannier_functions_output'][i]['im_re_ratio']

        return centers_spreads

    def get_bands_node(self):
        outputs = self._get_child_outputs()
        pw_bands = outputs.pw_bands
        wannier90_bands = AttributeDict()
        for key in pw_bands.keys():
            wannier90_bands[key] = pw_bands[key]
        wannier90_bands['band_structure'] = outputs.wannier90_bands.band_structure
        return pw_bands, wannier90_bands

    def get_skeaf(self) -> dict:
        outputs = self._get_child_outputs()
        if 'skeaf' not in outputs:
            return None
        skeaf_results = {}
        for band in outputs.skeaf.skeaf:
            frequency = outputs.skeaf.skeaf[band].frequency
            skeaf_results[band] = frequency
        return skeaf_results
