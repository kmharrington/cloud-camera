"""OCS plugin definition.

Registered under the ``ocs.plugins`` entry-point group in pyproject.toml so
that ``ocs-agent-cli`` can find the agents provided by this package.
"""

package_name = 'cloud_camera'
agents = {
    'CloudCameraAgent': {'module': 'cloud_camera.agent', 'entry_point': 'main'},
}
