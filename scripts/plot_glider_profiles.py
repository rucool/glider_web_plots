#!/usr/bin/env python

"""
Author: Lori Garzio on 7/10/2026
Last modified: 12/1/2026
Plot profiles of glider data, colored by time.
The full timeseries and last 48 hours
can be plotted. The default is to plot the full timeseries.
"""

import os
import argparse
import sys
import datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import yaml
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.colors as mcolors
import glider_web_plots.common as cf
from glider_web_plots.loggers import logfile_basename, setup_logger, logfile_deploymentname
plt.rcParams.update({'font.size': 14})


#def main(args):
def main(deployment, mode, time_range, loglevel, test):
    # deployment = args.deployment
    # mode = args.mode
    # time_range = args.time_range
    # loglevel = args.loglevel.upper()
    # test = args.test
    loglevel = loglevel.upper()

    logFile_base = os.path.join(os.path.expanduser('~'), 'glider_proc_log')  # for debugging
    #logFile_base = logfile_basename()
    logging_base = setup_logger('logging_base', loglevel, logFile_base)

    # find the root directory where glider deployments are stored
    data_home, deployments_root = cf.find_glider_deployments_rootdir(logging_base, test)

    # find the deployment imagery save directory filepaths
    save_dir, deployment_location = cf.find_glider_deployment_imagedir(logging_base, deployment, deployments_root, time_range, 'profile')

    if not os.path.isdir(os.path.join(deployment_location, 'proc-logs')):
        logging_base.error(f'{deployment} deployment proc-logs directory not found')
        sys.exit(1)

    logfilename = logfile_deploymentname(deployment, mode, 'website_plotting')
    logFile = os.path.join(deployment_location, 'proc-logs', logfilename)
    logging = setup_logger('logging', loglevel, logFile)

    # find the plotting variable config directory
    deployment_config_file = os.path.join(deployment_location, 'config', 'plot', 'plot_vars_glider.yml')
    if not os.path.isfile(deployment_config_file):
        logging.warning(f'Invalid deployment config file: {deployment_config_file}')
        sys.exit(1)
    
    with open(deployment_config_file) as f:
        plt_vars = yaml.safe_load(f)
    
    dsid = f'{deployment}-profile-sci-{mode}'
    server = 'http://slocum-data.marine.rutgers.edu//erddap'

    ds = cf.get_erddap_dataset(server, dsid)
    if ds is None:
        logging.error(f'No dataset returned for {dsid}')
        sys.exit(1)

    ds = ds.drop_dims(['trajectory', 'profile'])

    ds = cf.add_teos10_variables(ds)

    # define the depth variable to use for plotting
    try:
        ds.depth_interpolated
        depth_var = 'depth_interpolated'
    except AttributeError:
        depth_var = 'depth'
    
    if time_range == 'latest':
        ds = ds.where(ds.time >= (np.nanmax(ds.time) - np.timedelta64(2, 'D')), drop=True)

    ds = ds.swap_dims({'obs': 'profile_time'})
    ds = ds.assign_coords(depth_interpolated=ds.depth_interpolated)
    ds = ds.sortby(ds.profile_time)

    t0title = pd.to_datetime(np.nanmin(ds.time)).strftime('%Y-%m-%d %H:%M')
    t1title = pd.to_datetime(np.nanmax(ds.time)).strftime('%Y-%m-%d %H:%M')

    # get the current time in EST to add to the plot as a generation time (accounts for daylight savings)
    utc_time = dt.datetime.now(dt.timezone.utc)
    est_time = utc_time.astimezone(ZoneInfo('America/New_York'))
    curr_time = est_time.strftime('%Y-%m-%d %H:%M %Z')
    
    # find profiles
    ptimes = np.unique(ds.profile_time.values)
    if np.issubdtype(ptimes.dtype, np.number):
        ptimes_dt = pd.to_datetime(ptimes, unit='s', origin='unix')
    else:
        ptimes_dt = pd.to_datetime(ptimes)

    # make a color map for profiles based on profile time
    cmap = plt.cm.rainbow
    ptime_nums = mdates.date2num(ptimes_dt)
    vmin = np.nanmin(ptime_nums)
    vmax = np.nanmax(ptime_nums)
    if vmin == vmax:
        vmax = vmin + 1
    norm = mcolors.Normalize(vmin=vmin, vmax=vmax)
    
    for pv, info in plt_vars.items():
        try:
            variable = ds[info.get('variable', pv)]
        except KeyError:
            continue

        # apply some basic QC
        d = ds[depth_var]
        variable = cf.apply_qc(variable, d, qcmin=info.get('qcmin'), qcmax=info.get('qcmax'))
        
        scatter_args = dict(s=10, edgecolor='None')

        # plot profiles, colored by time
        if np.sum(~np.isnan(variable.values)) > 1:
            fig, ax = plt.subplots(figsize=(9, 10))
            plt.subplots_adjust(left=0.1, right=0.95, top=0.92)

            for i, pt in enumerate(ptimes):
                vpt = variable.sel(profile_time=pt)
                if np.sum(~np.isnan(vpt.values)) > 1:
                    ptime_num = ptime_nums[i]
                    scatter_args['color'] = cmap(norm(ptime_num))
                    xc = ax.scatter(vpt.values, vpt[depth_var].values, **scatter_args)

            # limit the x-axis to the min and max of the variable values
            xmin, xmax = ax.get_xlim()
            if info['min'] is not None:
                xmin = info['min']
            if info['max'] is not None:
                xmax = info['max']
            ax.set_xlim(xmin, xmax)
            
            ax.invert_yaxis()
            ax.set_ylabel('Depth (m)')
            ax.grid(ls='--', lw=.5)
            ax.ticklabel_format(useOffset=False)  # don't use scientific notation for ticks
            try:
                xlabel = f'{pv} ({variable.attrs["units"]})'
            except KeyError:
                xlabel = pv
            ax.set_xlabel(xlabel)
            figttl_profile = f'{info["title"]}\n{t0title} to {t1title}'
            ax.set_title(figttl_profile)

            # add colorbar to the right side of the plot for profile time
            sm = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
            sm.set_array([])
            cbar = fig.colorbar(sm, ax=ax, orientation='vertical', pad=0.01)
            cbar.set_label('Profile Time (UTC)', labelpad=12)
            cbar.ax.yaxis.set_major_formatter(mdates.DateFormatter('%m-%d\n%H:%M'))

            # # add generation time to the plot
            # cf.add_generation_time(fig, curr_time)

            sfilename = f'{dsid}_{pv}_profiles_largePng.png'
            sfile = os.path.join(save_dir, sfilename)
            plt.savefig(sfile, dpi=300)

            sfilename = f'{dsid}_{pv}_profiles_tn.png'
            sfile = os.path.join(save_dir, sfilename)
            plt.savefig(sfile, dpi=35)
            plt.close()


if __name__ == '__main__':
    deployment = 'uvi_01-20261110T1759' # ru29-20260623T2102-profile-sci-rt nrt_SEA044_M121
    mode = 'rt'  # rt delayed
    time_range = 'latest'
    ll = 'info'
    test = True
    main(deployment, mode, time_range, ll, test) 
    # arg_parser = argparse.ArgumentParser(description='Plot profiles of glider data',
    #                                      formatter_class=argparse.ArgumentDefaultsHelpFormatter)

    # arg_parser.add_argument('deployment',
    #                         type=str,
    #                         help='Glider deployment dataset ID')

    # arg_parser.add_argument('-mode',
    #                         dest='mode',
    #                         default='rt',
    #                         choices=['rt', 'delayed'],
    #                         help='Glider data mode (default is rt)')

    # arg_parser.add_argument('-time_range',
    #                         dest='time_range',
    #                         default='synoptic',
    #                         choices=['synoptic', 'latest'],
    #                         help='Time range for plotting (default is synoptic)')

    # arg_parser.add_argument('-l', '--loglevel',
    #                         help='Verbosity level',
    #                         type=str,
    #                         choices=['debug', 'info', 'warning', 'error'],
    #                         default='info')

    # arg_parser.add_argument('-test', '--test',
    #                         help='Point to the environment variable key GLIDER_DATA_HOME_TEST for testing.',
    #                         action='store_true')

    # parsed_args = arg_parser.parse_args()
    # sys.exit(main(parsed_args))
