#! /usr/bin/env python

"""
Author: Lori Garzio on 11/12/2026
Last modified: 12/1/2026
"""

import os
import re
from datetime import timezone
import gsw
from erddapy import ERDDAP
import numpy as np
import xarray as xr
from dateutil import parser


def add_generation_time(fig, tm):
    """Add generation time stamp in the bottom left margin outside the plot region"""
    # fig.text(0.03, 0.03, f'Generated: {tm}', fontsize=9, verticalalignment='bottom',
    #          bbox=dict(boxstyle='round', facecolor='white', alpha=0.7))
    fig.text(0.03, 0.03, f'Generated: {tm}', fontsize=11, verticalalignment='bottom')


def add_profile_time(ds, profile_var='profile_num'):
    """Add a profile_time variable to a glider dataset which is the 
    mean time of each profile"""
    profile_times = np.array([])
    profiles = np.unique(ds[profile_var].values)
    for p in profiles:
        idx = np.where(ds[profile_var].values == p)[0]
        pt = float(np.nanmean(ds.time.values[idx].astype('datetime64[s]').astype('int64')))
        profile_times = np.append(profile_times, [pt] * len(idx))       
    
    attrs = {
        'long_name': 'Profile Time', 
        'standard_name': 'profile_time', 
        'units': 'seconds since 1970-01-01 00:00:00',
        'comment': 'Unique identifier of the profile. The profile ID is the mean profile timestamp'
        }
    da = xr.DataArray(profile_times, coords=ds[profile_var].coords, dims=ds[profile_var].dims,
                                  name='profile_time', attrs=attrs)
    
    ds['profile_time'] = da
    return ds


def add_teos10_variables(ds):
    """Add TEOS-10 absolute salinity, conservative temperature, and potential
    density (referenced to the sea surface) to a glider dataset that has
    'salinity' (practical), 'temperature' (in-situ), 'pressure',
    'latitude', and 'longitude' variables. Added as NEW variables
    (absolute_salinity, conservative_temperature, potential_density) -
    the raw pulled salinity/temperature/density are left untouched, so
    callers that need the original practical/in-situ values still have
    them."""
    sa = gsw.SA_from_SP(ds['salinity'].values, ds['pressure'].values,
                         ds['longitude'].values, ds['latitude'].values)
    ct = gsw.CT_from_t(sa, ds['temperature'].values, ds['pressure'].values)
    potential_density = gsw.rho(sa, ct, 0)

    ds['absolute_salinity'] = ds['salinity'].copy(data=sa)
    ds['absolute_salinity'].attrs.update(units='g kg-1', long_name='Absolute Salinity',
                                          standard_name='sea_water_absolute_salinity')

    ds['conservative_temperature'] = ds['temperature'].copy(data=ct)
    ds['conservative_temperature'].attrs.update(units='degrees_Celsius', long_name='Conservative Temperature',
                                                 standard_name='sea_water_conservative_temperature')

    ds['potential_density'] = ds['density'].copy(data=potential_density)
    ds['potential_density'].attrs.update(units='kg m-3', long_name='Potential Density',
                                          standard_name='sea_water_potential_density')

    return ds


def apply_qc(da, d, qcmin=None, qcmax=None):
    # Apply basic quality control to a DataArray
    # d is the depth variable

    # find indices where depth is shallower than 1 m and mask those values
    idx = np.argwhere(d.values < 1)
    if idx.size > 0:
        da.values[idx.T] = np.nan

    if qcmin is not None:
        da = da.where(~(da < qcmin), np.nan)
    if qcmax is not None:
        da = da.where(~(da > qcmax), np.nan)

    return da


def find_glider_deployment_imagedir(logger, deployment, deployments_root, time_range, plt_version):
    """
    Find the glider deployment imagery save directory where plots are saved.
    :param logger: logger object
    :param deployment: glider deployment/trajectory name e.g. ru44-20250306T0038
    :param deployments_root: root directory for glider deployments
    :param time_range: time range to plot (synoptic, latest)
    :param plt_version: version of the plot (profile, timeseries)
    :return: deployment_location
    """
    glider_regex = re.compile(r'^(.*)-(\d{8}T\d{4})')
    match = glider_regex.search(deployment)
    if match:
        try:
            (glider, trajectory) = match.groups()
            try:
                trajectory_dt = parser.parse(trajectory).replace(tzinfo=timezone.utc)
            except ValueError as e:
                logger.error('Error parsing trajectory date {:s}: {:}'.format(trajectory, e))
                trajectory_dt = None
                deployment_location = None

            if trajectory_dt:
                trajectory = '{:s}-{:s}'.format(glider, trajectory_dt.strftime('%Y%m%dT%H%M'))
                deployment_name = os.path.join('{:0.0f}'.format(trajectory_dt.year), trajectory)

                # Create fully-qualified path to the deployment location
                deployment_location = os.path.join(deployments_root, deployment_name)

                if os.path.isdir(deployment_location):
                    # Set the deployment image save directory, 
                    # TODO fix this when we have a better way to handle the imagery save directory
                    savedir = os.path.join(deployment_location, 'imagery', 'erddap', time_range, plt_version)

                else:
                    logger.warning(f'Deployment location does not exist: {deployment_location}')
                    deployment_location = None
                    savedir = None

        except ValueError as e:
            logger.error(f'Error parsing invalid deployment name {deployment}: {e}')
            deployment_location = None
            savedir = None
    else:
        logger.error(f'Cannot pull glider name from {deployment}')
        deployment_location = None
        savedir = None

    return savedir, deployment_location


def find_glider_deployments_rootdir(logger, test):
    # Find the glider deployments root directory
    if test:
        envvar = 'GLIDER_DATA_HOME_TEST'
    else:
        envvar = 'GLIDER_DATA_HOME'

    data_home = os.getenv(envvar)

    if not data_home:
        logger.error('{:s} not set'.format(envvar))
        return 1, 1
    elif not os.path.isdir(data_home):
        logger.error('Invalid {:s}: {:s}'.format(envvar, data_home))
        return 1, 1

    deployments_root = os.path.join(data_home, 'deployments')
    if not os.path.isdir(deployments_root):
        logger.warning('Invalid deployments root: {:s}'.format(deployments_root))
        return 1, 1

    return data_home, deployments_root


def get_erddap_dataset(server, ds_id, variables=None, constraints=None):
    e = ERDDAP(server=server,
               protocol='tabledap',
               response='nc')
                      
    e.dataset_id = ds_id
    if constraints:
        e.constraints = constraints
    if variables:
        e.variables = variables
    
    try:
        ds = e.to_xarray(requests_kwargs={"timeout": 60})  # timeout 60 seconds
    except Exception as err:
        print(f'Error downloading dataset {ds_id} from ERDDAP server {server}: {err}')
        ds = None
    
    return ds

