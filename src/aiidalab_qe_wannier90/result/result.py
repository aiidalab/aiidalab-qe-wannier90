"""Wannier90 results view widgets"""

from aiidalab_qe.common.bands_pdos import BandsPdosModel, BandsPdosWidget
from aiidalab_qe.common.panel import ResultsPanel
import ipywidgets as ipw
from .model import Wannier90ResultsModel
from .utils import create_download_link, plot_skeaf
from table_widget import TableWidget
import plotly.graph_objs as go
import plotly.express as px
from weas_widget import WeasWidget
import ast
import numpy as np
from ..utils import process_xsf_file

from aiidalab_qe.common.infobox import InAppGuide

# Define a threshold for considering atoms "almost equally distant"
DISTANCE_THRESHOLD = 0.01
BAND_DISTANCE_WARNING_MEV = 10.0  # show warning if distance exceeds this threshold (in meV)
# Wannier bands of the two spin channels: darker than the semi-transparent DFT bands
WANNIER_BANDS_SPIN_COLORS = {'(↑)': '#8b0000', '(↓)': '#00008b'}

ISOSURFACE_COLOR = {
    'positive': [1.0, 1.0, 0.0, 0.8],
    'negative': [0.0, 1.0, 1.0, 0.8],
}

class Wannier90ResultsPanel(ResultsPanel[Wannier90ResultsModel]):

    def _render(self):
        """Render the Wannier90 results panel."""
        self._model.fetch_result()

        # Retrieve band structures
        pw_bands, wannier90_bands = self._model.get_bands_node()
        wannier90_bands['trace_settings'] = {'dash': 'dash',
                                             'shape': 'linear',
                                             'color': 'red'}
        model = BandsPdosModel(
            bands=pw_bands,
            external_bands={'Wannier-interpolated bands': wannier90_bands},
            plot_settings={'bands_trace_settings': {'name': 'DFT bands'}},
        )

        # Create and render the bands/PDOS widget
        bands_widget = BandsPdosWidget(model=model)
        bands_widget.render()
        # The trace settings above apply to both spin channels: give them different colours
        for trace in model.plot.data:
            for spin, color in WANNIER_BANDS_SPIN_COLORS.items():
                if trace.name == f'Wannier-interpolated bands {spin}':
                    trace.line.color = color

        # Yellow warning if bands distance > 10 meV
        bands_distance_warning_widget = ipw.HTML()
        bands_distance_mev = self._model.bands_distance * 1000.0

        # Spin channel selector, only shown for collinear spin-polarised runs
        self.spin_channel_selector = ipw.ToggleButtons(
            options=[('Spin up', '_up'), ('Spin down', '_down')],
            description='Spin channel:',
            style={'description_width': 'initial'},
        )
        if len(self._model.spin_channels) > 1:
            self.spin_channel_selector.value = self._model.spin_channel
        else:
            self.spin_channel_selector.layout.display = 'none'
        self.spin_channel_selector.observe(self._on_spin_channel_change, names='value')

        # Wannier90 outputs summary (merged with bands distance)
        self.wannier90_outputs_parameters = ipw.HTML()
        show_bands_distance_warning = False
        if bands_distance_mev > BAND_DISTANCE_WARNING_MEV:
            show_bands_distance_warning = True
            bands_distance_warning_widget.value = f"""
            <div style="
                margin: 12px 0;
                padding: 12px 14px;
                border: 1px solid #f1c40f;
                background: #fff8db;
                color: #7a5f00;
                border-radius: 8px;
                font-size: 14px;
                line-height: 1.4;
            ">
                <strong>Warning:</strong>
                Current bands distance: {bands_distance_mev:.3f} meV > 10 meV.
                Considering rerunning this workflow by activating
                <em>Exhaustive PDWF parameters scan</em>, in the
                settings panel of the Wannier90 plugin (step 2), if you have not already done so.
                <br>
            </div>
            """

        # Omega convergence plots
        self.omega_plots = ipw.HBox()

        # Structure
        self.structure_viewer = WeasWidget()
        atoms = self._model.structure.get_ase()
        self.structure_viewer.from_ase(atoms)
        self.structure_viewer.avr.model_style = 1
        self.structure_viewer.avr.color_type = 'VESTA'
        self.structure_viewer.avr.boundary = [[-0.05, 1.05], [-0.05, 1.05], [-0.05, 1.05]]
        self.isovalue = ipw.FloatSlider(
            value=0.1,
            min=0.01,
            max=1.0,
            step=0.01,
            description='Isovalue:',
            style={'description_width': 'initial'},
            continuous_update=False,
            layout=ipw.Layout(width='320px'),
        )
        self.isovalue.observe(self._on_isovalue_change, names='value')
        self.supercell_label = ipw.HTML('Supercell:')
        self.supercell_a = ipw.BoundedIntText(
            value=1,
            min=1,
            max=9,
            step=1,
            layout=ipw.Layout(width='60px'),
        )
        self.supercell_b = ipw.BoundedIntText(
            value=1,
            min=1,
            max=9,
            step=1,
            description='',
            layout=ipw.Layout(width='60px'),
        )
        self.supercell_c = ipw.BoundedIntText(
            value=1,
            min=1,
            max=9,
            step=1,
            description='',
            layout=ipw.Layout(width='60px'),
        )
        self.supercell_a.observe(self._on_supercell_size_change, names='value')
        self.supercell_b.observe(self._on_supercell_size_change, names='value')
        self.supercell_c.observe(self._on_supercell_size_change, names='value')
        filename = f'aiida_{int(1):05d}.xsf'
        self.download_xsf = ipw.HTML('No Wannier function selected for download.')
        # Isosurface
        self.isosurface_data = {}
        structure_viewer_section = ipw.VBox([
            ipw.HTML('<h3>Wannier functions in real space</h3>'),
            self.isovalue,
            ipw.HBox([self.supercell_label, self.supercell_a, self.supercell_b, self.supercell_c]),
            ipw.HTML(
                '<div style="font-size: 12px; color: #0b4f6c; background: #e8f4fb; '
                'border: 1px solid #b8dff0; padding: 8px 10px; border-radius: 6px; line-height: 1.35;">'
                '<b>Note</b>: This only repeats the crystal structure unit cell, the Wannier functions are not repeated here. In principle, the Wannier functions are defined on a supercell whose size is identical to the size of kpoint grid of the nscf calculation. To save computational cost, the real-space Wannier functions (xsf or cube files) are truncations of the original Wannier functions. If you observe some artifacts in the visualization, try increasing the `wannier_plot_supercell` input parameter of wannier90.'
                '</div>'
            ),
            self.structure_viewer,
        ],
        layout=ipw.Layout(width='80%', margin='10px 0')
        )

        # Wannier centers and spreads table
        self.table = TableWidget(style={'margin-top': '10px'})
        self.table.observe(self.on_single_row_select, 'selectedRowId')
        self.table_description = ipw.HTML(
            'Click on a table row to visualize on the bottom the corresponding Wannier function in real space.'
        )
        table_section = ipw.VBox([
            ipw.HTML('<h3>Wannier centers and spreads</h3>'),
            self.table_description,
            self.table
        ])

        self.skeaf_container = ipw.VBox([
            ipw.HTML('<h2>Fermi surface</h2>'),
            ipw.HTML('<h3>de Haas van Alphen (dHva) frequencies</h3>'),
            InAppGuide(identifier='dHvA-results'),
        ])

        # de Haas van Alphen (dHvA) frequencies
        skeaf_data = self._model.get_skeaf()  # dictionary {band: frequency_array}
        if skeaf_data is not None:
            self.plot_skeaf = plot_skeaf(skeaf_data)
            self.skeaf_container.children += (self.plot_skeaf,)
        else:
            # hide the skeaf container if no data is available
            self.skeaf_container.layout.display = 'none'

        # Downloads section
        self.download_files = ipw.VBox()

        download_section_items = [
            ipw.HTML('<h2>Download files</h2>'),
            ipw.HTML('<h3>Real-space Wannier functions</h3>'),
            self.download_xsf,
            ipw.HTML(
                '<div style="font-size: 13px; color: #555; margin: 6px 0 14px;">'
                'Select a Wannier function in the table above to enable its download.'
                '<br>If you want to download all WFs together, go to the main results section, '
                'open the "Summary" tab, and use "Download the data".'
                '</div>'
            ),
            self.download_files,
        ]

        self._update_spin_channel_widgets()

        # Arrange components in the panel
        self.children = [
            ipw.VBox([
                ipw.HTML('<h2>DFT and Wannier-interpolated electronic band structure</h2>'),
                InAppGuide(identifier='wannier90-band-results'),
                bands_widget,
            ]),
            ipw.VBox([
                ipw.HTML('<h2>Wannierization details</h2>'),
                InAppGuide(identifier='wannierization-details'),
                self.spin_channel_selector,
                self.wannier90_outputs_parameters,
                bands_distance_warning_widget if show_bands_distance_warning else ipw.HTML(''),
                self.omega_plots,
                InAppGuide(identifier='wannier90-centers-spreads'),
                table_section,
                structure_viewer_section,
            ]),
            self.skeaf_container,
            InAppGuide(identifier='wannier90-download'),
            ipw.VBox(download_section_items)
        ]

    def _on_spin_channel_change(self, change):
        self._model.select_spin_channel(change['new'])
        # Clear the Wannier function shown for the previous spin channel
        self.table.selectedRowId = -1
        self.isosurface_data = {}
        self.structure_viewer.any_mesh.settings = []
        self.structure_viewer.avr.selected_atoms_indices = []
        self.download_xsf.value = 'No Wannier function selected for download.'
        self._update_spin_channel_widgets()

    def _update_spin_channel_widgets(self):
        """Show the results of the spin channel currently selected in the model."""
        self.wannier90_outputs_parameters.value = self._get_wannier90_summary_html()
        self.omega_plots.children = self._get_omega_plots()
        self.table.from_data(
            self._model.wannier_centers_spreads['data'],
            columns=self._model.wannier_centers_spreads['columns']
        )
        self.wannier90_plot_retrieved = self._model.retrieved
        self.download_files.children = self._get_download_file_items()

    def _get_wannier90_summary_html(self):
        wannier90_outputs = self._model.wannier90_outputs
        bands_distance = self._model.bands_distance
        omega_tot = (
            wannier90_outputs['Omega_D']
            + wannier90_outputs['Omega_I']
            + wannier90_outputs['Omega_OD']
        )

        bands_distance_mev = bands_distance * 1000.0

        return (
            f"""
            <div style="margin-top:10px; padding:15px;">
            <table style="width:60%; border-collapse:collapse; text-align:left; font-size:14px;">
                <tr>
                    <td><b>Number of WFs:</b></td>
                    <td>{wannier90_outputs['number_wfs']}</td>
                </tr>
                <tr>
                    <td><b>Total spread Ω<sub>tot</sub>:</b></td>
                    <td>{omega_tot:.3f} Å²</td>
                </tr>
                <tr>
                    <td><b>Components of the spread:</b></td>
                    <td>
                        Ω<sub>D</sub>: {wannier90_outputs['Omega_D']:.3f} Å² &nbsp;&nbsp;
                        Ω<sub>I</sub>: {wannier90_outputs['Omega_I']:.3f} Å² &nbsp;&nbsp;
                        Ω<sub>OD</sub>: {wannier90_outputs['Omega_OD']:.3f} Å²
                    </td>
                </tr>
                <tr>
                    <td><b>Band distance:</b></td>
                    <td>{bands_distance_mev:.3f} meV</td>
                </tr>
            </table>
            </div>
            """
        )

    def _get_omega_plots(self):
        omega_is = self._model.omega_is
        fig = px.line(
            x=range(len(omega_is)), y=omega_is,
            title='Convergence of Ωᵢ'
        )
        fig.update_yaxes(title='Ωᵢ')
        fig.update_xaxes(title='Number of iterations')
        self.plot_omega_is = go.FigureWidget(fig)

        omega_tots = self._model.omega_tots
        fig = px.line(
            x=range(len(omega_tots)), y=omega_tots,
            title='Convergence of Ωₜₒₜ'
        )
        fig.update_yaxes(title='Ωₜₒₜ')
        fig.update_xaxes(title='Number of iterations')
        self.plot_omega_tots = go.FigureWidget(fig)
        return [self.plot_omega_is, self.plot_omega_tots]

    def _get_download_file_items(self):
        tb_links = []
        wsvec_links = []
        fermi_links = []
        for filename in self._model.retrieved.list_object_names():
            if filename.endswith('_tb.dat'):
                tb_links.append(create_download_link(
                    self._model.retrieved,
                    filename,
                    description='Download tight-binding model (_tb.dat Wannier90 format)',
                ))
            elif filename.endswith('_wsvec.dat'):
                wsvec_links.append(create_download_link(
                    self._model.retrieved,
                    filename,
                    description='Download Wigner-Seitz cell information (_wsvec.dat Wannier90 format)',
                ))
            elif filename.endswith('.bxsf'):
                fermi_links.append(create_download_link(
                    self._model.retrieved,
                    filename,
                    description=f'Download Fermi surface ({filename})',
                ))

        items = []
        if tb_links:
            items += [
                ipw.HTML('<h3>Hamiltonian in WF representation</h3>'),
                ipw.VBox(tb_links),
            ]
        if wsvec_links:
            items += [
                ipw.HTML(
                    '<div style="font-size: 13px; color: #555; margin-top: 6px;">'
                    'When using the tight-binding model, you may also need the following file:'
                    '</div>'
                ),
                ipw.VBox(wsvec_links),
            ]
        if fermi_links:
            items += [
                ipw.HTML('<h3>Fermi surface</h3>'),
                ipw.VBox(fermi_links),
            ]
        return items

    def on_single_row_select(self, change):
        id = change.get('new')
        if id is None or id < 1:
            return

        self._plot_wannier_function()
        if f'aiida_{int(id):05d}.xsf' not in self.wannier90_plot_retrieved.list_object_names():
            self.download_xsf.value = 'Real-space Wannier functions were not computed in this calculation.'
            return
        self.download_xsf.value = create_download_link(
            self.wannier90_plot_retrieved, f'aiida_{int(id):05d}.xsf',
            description=f'Download real-space WF #{id} (XSF format)',
        ).value

    def _plot_wannier_function(self, isovalue=None):
        """Plot the Wannier function corresponding to the selected row in the table."""

        # Get center for the selected row
        id = self.table.selectedRowId
        try:
            center_str = next(row['centers_final'] for row in self.table.data if row['id'] == id)
            center = ast.literal_eval(center_str)
        except StopIteration:
            return
        except Exception:
            # Fallback if parsing fails
            return

        atoms = self._model.structure.get_ase()
        positions = atoms.get_positions()
        distances = np.linalg.norm(positions - center, axis=1)

        # Find minimum distance and atoms within threshold
        min_distance = float(np.min(distances))
        indices = np.where(np.abs(distances - min_distance) < DISTANCE_THRESHOLD)[0]
        self.structure_viewer.avr.selected_atoms_indices = indices.tolist()

        key = f'aiida_{int(id):05d}'
        # Check if the xsf file exists in the retrieved folder
        if f'{key}.xsf' not in self.wannier90_plot_retrieved.list_object_names():
            return

        if key not in self.isosurface_data:
            data = process_xsf_file(folder=self.wannier90_plot_retrieved, prefix=key)
            if data is None:
                return
            self.isosurface_data[key] = data
            self.isovalue.value = self.isosurface_data[key].get('isovalue', 0.1)

        if isovalue and isovalue != self.isosurface_data[key].get('isovalue', None):
            data = process_xsf_file(folder=self.wannier90_plot_retrieved, prefix=key, isovalue=isovalue)
            if data is None:
                return
            self.isosurface_data[key] = data

        if key in self.isosurface_data:
            mesh = self.isosurface_data[key].get('mesh_data', {})
            data = []
            for item in ['positive', 'negative']:
                try:
                    vertices = mesh[f'{key}_{item}_vertices'].tolist()
                    faces = mesh[f'{key}_{item}_faces'].tolist()
                except KeyError:
                    continue
                data.append({
                    'name': item,
                    'color': ISOSURFACE_COLOR[item],
                    'material': 'Standard',
                    'position': [0, 0.0, 0.0],
                    'vertices': vertices,
                    'faces': faces,
                })

        self.structure_viewer.any_mesh.settings = data

    def _on_isovalue_change(self, change):
        """Handle isovalue change event."""
        self._plot_wannier_function(
            isovalue=change['new']
        )

    def _on_supercell_size_change(self, change):
        """Handle supercell size change event."""
        self._update_supercell_boundary()
        self.structure_viewer.avr.draw()

    def _update_supercell_boundary(self):
        """Update the structure viewer boundary based on the supercell size."""
        sizes = (self.supercell_a.value, self.supercell_b.value, self.supercell_c.value)
        bounds = []
        for size in sizes:
            half = (size - 1) / 2
            bounds.append([-half - 0.05, half + 1.05])
        self.structure_viewer.avr.boundary = bounds
