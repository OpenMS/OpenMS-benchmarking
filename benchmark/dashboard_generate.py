#!/usr/bin/env python3
"""Generate the static OpenMS benchmark dashboard.

    benchmark run -> JSON result -> dashboard_generate.py -> dashboard.html

The dashboard is the primary view over the stored benchmark results. It reads
the same result tree as the report renderer (benchmark/report/report_generate.py,
imported as a library) and never keeps data of its own.

Views (tabbed, like a typical CI benchmark dashboard):

  Latest          one card per benchmark dataset series with the latest run:
                  every metric the run records, plus commit, run date, runtime
                  source and status.
  History         per dataset series, three charts over the real run dates:
                  identifications, runtime and peak RSS. Every recorded run
                  is one dot on the line, as the Sage page draws them, and a
                  wide hit area that a pointer or Tab reaches, with a tooltip
                  and a spoken label. A switch also groups five runs into one
                  dot, so a long history stays readable. A missing value is a
                  gap, never a zero.
  Table           every stored run, filterable by dataset/benchmark. The rows
                  keep the order the results tree gives them.
  Quantification  only what the stored results actually support. The current
                  result schema has no per-protein-group ratios or replicate
                  CVs, so the view says so instead of inventing numbers; it
                  shows the aggregate ProteoBench reference scores that do
                  exist and one box plot per software over the stored
                  ProteoBench submissions, each marked as reference context.

Rules enforced here:

  * One series = (benchmark, dataset, runtime source, configuration). Series
    are never merged, so different datasets, SOURCE builds and PACKAGE runs
    stay apart.
  * Only recorded measurements are shown. A metric a run does not record is
    reported as "not recorded", never as 0.
  * Runs without a usable timestamp cannot be placed on a time axis; they are
    counted and named, not silently pinned to an arbitrary date.
  * Runtime and memory are run measurements on shared CI hardware, not a
    quality verdict; the page says so wherever they appear.

Stdlib only, no network, no external scripts or styles.
"""

import argparse
import datetime as _dt
import glob
import html
import importlib.util
import json
import math
import os
import re
import statistics
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPORT_PATH = os.path.join(_HERE, "report", "report_generate.py")
_spec = importlib.util.spec_from_file_location("report_generate", _REPORT_PATH)
rg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rg)

_SITE_TEXT_PATH = os.path.join(_HERE, "site_text.py")
_spec = importlib.util.spec_from_file_location("site_text", _SITE_TEXT_PATH)
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)

#: OpenMS project website. The logo in the page header links here.
OPENMS_SITE_URL = "https://www.openms.de"


# ---------------------------------------------------------------------------
# Official OpenMS logo (openms.org/press-kit), inlined so the page needs no
# network. Two copies: white wordmark for dark, dark wordmark for light.
# ---------------------------------------------------------------------------
LOGO_DARK = '''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 841.89 595.28"><defs><linearGradient id="openms-brand-dark" x1="44.08" y1="305.27" x2="811.73" y2="305.27" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#ffb401"/><stop offset="0" stop-color="#ffb201"/><stop offset=".05" stop-color="#ff9701"/><stop offset=".11" stop-color="#ff8401"/><stop offset=".16" stop-color="#ff7901"/><stop offset=".22" stop-color="#ff7501"/><stop offset=".54" stop-color="#ff03cb"/><stop offset=".77" stop-color="#b503ff"/><stop offset=".91" stop-color="#3157e9"/></linearGradient></defs><g><path fill="url(#openms-brand-dark)" d="m66.73,375.03h-22.65v-72.54h22.66v72.54h-.01Zm37.41-72.54h-22.65v107.23h22.66v-107.23h0Zm37.41,0h-22.65v162.9h22.66v-162.9h0Zm37.41,0h-22.66v84.77h22.66v-84.77Zm94.61,0h-22.66v46.45h22.66v-46.45Zm37.4,0h-22.66v133.17h22.66v-133.17Zm37.41,0h-22.66v66.86h22.66v-66.86Zm82.38,0h-22.66v92.91h22.66v-92.91Zm37.41,0h-22.66v122.17h22.66v-122.17Zm37.41,0h-22.66v151.52h22.66v-151.52Zm93.77-103.03h-22.66v103.03h22.66v-103.03Zm37.41,63.2h-22.66v39.83h22.66v-39.83h0Zm62.74-63.2h-22.66v103.03h22.66v-103.03Zm37.41-54.31h-22.66v157.33h22.66v-157.33Zm37.41,90.36h-22.66v66.98h22.66v-66.98Zm37.41,27.15h-22.66v39.83h22.66v-39.83Z"/><g><g><g><path fill="#fff" d="m38.31,208.47c0-39.2,29.98-68.41,70.72-68.41s70.52,29.02,70.52,68.41-30.17,68.41-70.52,68.41c-40.74-.01-70.72-29.22-70.72-68.41Zm127.02,0c0-32.09-24.02-55.73-56.3-55.73s-56.69,23.64-56.69,55.73,24.21,55.73,56.69,55.73c32.28-.01,56.3-23.65,56.3-55.73Z"/><path fill="#fff" d="m109.03,282.82c-21.23,0-40.68-7.53-54.77-21.19-14.11-13.68-21.89-32.56-21.89-53.16s7.77-39.49,21.89-53.17c14.09-13.66,33.54-21.18,54.77-21.18,43.59,0,76.46,31.96,76.46,74.35s-32.87,74.35-76.46,74.35Zm0-136.82c-37.54,0-64.78,26.27-64.78,62.47s27.24,62.46,64.78,62.47c17.99,0,34.42-6.31,46.26-17.76,11.81-11.43,18.32-27.31,18.32-44.71s-6.51-33.28-18.32-44.71c-11.84-11.45-28.27-17.76-46.26-17.76Zm0,124.14c-35.71,0-62.63-26.51-62.63-61.67s26.93-61.67,62.63-61.67,62.24,26.51,62.24,61.67-26.76,61.66-62.24,61.67Zm0-111.46c-29.41,0-50.75,20.94-50.75,49.79s21.34,49.79,50.75,49.79c29.18,0,50.36-20.95,50.36-49.79s-21.18-49.79-50.36-49.79Z"/></g><g><path fill="#fff" d="m310.99,225.18c0,30.75-21.52,51.5-50.35,51.5-16.14,0-29.98-6.92-38.43-19.99v56.31h-13.64v-138.36h13.07v19.99c8.26-13.45,22.29-20.76,39.01-20.76,28.82,0,50.34,20.76,50.34,51.31Zm-13.64,0c0-23.44-16.33-39.39-37.66-39.39s-37.66,15.95-37.66,39.39,16.14,39.39,37.66,39.39,37.66-15.75,37.66-39.39Z"/><path fill="#fff" d="m228.15,318.94h-25.52v-150.24h24.95v10.31c8.93-7.16,20.38-11.08,33.07-11.08,32.61,0,56.28,24.08,56.28,57.25s-23.67,57.44-56.29,57.44c-12.55,0-23.68-3.7-32.49-10.64v46.96Zm-13.64-11.88h1.76v-70.5l1.7,2.63c-1.23-4.36-1.88-9.06-1.88-14.01,0-4.43.52-8.66,1.51-12.62l-1.9,3.09v-35.07h-1.19v126.48Zm35.68-37.5c3.3.78,6.8,1.17,10.45,1.17,26.15,0,44.41-18.73,44.41-45.56s-18.26-45.37-44.4-45.37c-.87,0-1.73.02-2.59.07.54-.02,1.08-.03,1.63-.03,25.26,0,43.6,19.06,43.6,45.33s-18.34,45.33-43.6,45.33c-3.29,0-6.47-.32-9.5-.95Zm9.5-77.83c-18.68,0-31.72,13.75-31.72,33.45s13.04,33.45,31.72,33.45,31.72-13.75,31.72-33.45-13.04-33.45-31.72-33.45Z"/></g><g><path fill="#fff" d="m413.03,251.32l7.69,8.84c-9.03,10.76-22.87,16.52-38.82,16.52-31.51,0-53.23-21.52-53.23-51.5s20.95-51.31,49.97-51.31c27.09,0,47.46,19.79,48.42,48.23l-83.01,16.14c5,16.34,19.22,26.33,38.05,26.33,12.48,0,23.44-4.41,30.93-13.25Zm-71.1-27.1c0,1.54,0,2.88.19,4.23l71.29-13.84c-2.88-16.53-16.14-29.02-34.78-29.02-21.52.01-36.7,15.76-36.7,38.63Z"/><path fill="#fff" d="m381.9,282.62c-16.74,0-31.86-5.75-42.58-16.19-10.7-10.43-16.59-25.07-16.59-41.25,0-33.17,23.51-57.25,55.91-57.25,30.44,0,53.3,22.7,54.36,53.97l.17,5.06-80.83,15.72c5.58,10.1,16.29,15.95,29.76,15.95,11.09,0,20.22-3.86,26.4-11.15l4.47-5.28,15.56,17.89-3.26,3.89c-10.09,12.02-25.49,18.64-43.37,18.64Zm-16.99-100.9c-18.36,5.39-30.3,21.77-30.3,43.46,0,26.82,19.45,45.56,47.29,45.56,11.65,0,21.89-3.39,29.49-9.67-7.89,6.13-18.02,9.44-29.29,9.44-21.21,0-37.97-11.7-43.73-30.53l-1.93-6.31.41-.08-.61-4.31c-.25-1.76-.25-3.36-.25-5.06,0-12.57,4.23-23.93,11.92-31.99,4.66-4.88,10.47-8.45,17-10.51Zm13.72,9.81c-17.45,0-29.47,11.83-30.66,29.73l58.09-11.28c-4.18-11.38-14.43-18.46-27.42-18.46Zm17.76-8.17c11.89,5.37,20.43,16.21,22.87,30.23l.67,3.84.79-.15c-2.04-15.91-11.12-28.19-24.33-33.92Z"/></g><g><path fill="#fff" d="m547.93,217.11v79.82h-13.64v-78.47c0-21.33-11.15-32.28-30.36-32.28-21.72,0-35.36,13.45-35.36,36.51v53.04h-13.64v-101.09h13.07v18.64c7.3-12.3,20.95-19.41,38.43-19.41,24.59,0,41.5,14.22,41.5,43.24Z"/><path fill="#fff" d="m553.87,302.49h-25.52v-84.03c0-17.72-7.99-26.34-24.42-26.34-18.7,0-29.42,11.14-29.42,30.57v58.98h-25.52v-112.97h24.95v9.23c8.58-6.47,19.8-10,32.49-10,29.71,0,47.44,18.39,47.44,49.18v85.38Zm-13.64-11.5h1.76v-73.88c0-24.05-12.63-37.3-35.56-37.3-3.51,0-6.84.31-9.96.93,2.38-.33,4.87-.5,7.46-.5,23.07,0,36.3,13.93,36.3,38.22v72.53Zm-79.36-21.2h1.76v-47.1c0-3.59.3-7,.88-10.2l-1.45,2.44v-34.35h-1.19v89.21Z"/></g></g><g><g><path fill="#fff" d="m674.02,328.42v134.51h-13.64v-107.61l-52.84,90.51h-6.73l-52.84-89.94v107.04h-13.64v-134.51h15.79l54.35,99.74,55.19-99.74h14.36Z"/><path fill="#fff" d="m679.96,468.87h-25.52v-91.59l-43.49,74.49h-13.54l-43.5-74.04v91.14h-25.52v-146.39h25.25l50.87,93.34,51.65-93.34h23.8v146.39Zm-13.64-11.88h1.76v-122.63h-1.76v122.63Zm-126.05,0h1.76v-122.63h-1.76v122.63Zm1.94-122.63l60.44,102.88-56.06-102.88h-4.38Zm120.95,0l-46.79,84.56,49.37-84.56h-2.58Z"/></g><g><path fill="#fff" d="m704.96,446.6l5.57-10.95c9.61,9.42,26.71,16.33,44.39,16.33,25.17,0,36.12-10.57,36.12-23.83,0-36.9-82.82-14.22-82.82-63.99,0-19.79,15.37-36.9,49.58-36.9,15.18,0,30.94,4.42,41.7,11.92l-4.81,11.34c-11.53-7.5-24.98-11.14-36.9-11.14-24.6,0-35.55,10.95-35.55,24.41,0,36.9,82.82,14.6,82.82,63.6,0,19.79-15.76,36.7-50.15,36.7-20.17,0-39.96-7.12-49.95-17.49Z"/><path fill="#fff" d="m754.91,470.03c-21.64,0-42.93-7.58-54.23-19.31l-2.93-3.04,11.16-21.94,5.78,5.67c9.07,8.89,24.86,14.63,40.23,14.63,19.18,0,30.18-6.52,30.18-17.89s-10.33-14.92-32.25-20.26c-22.53-5.49-50.57-12.32-50.57-43.73,0-12.07,5.01-22.88,14.1-30.44,9.76-8.11,24.08-12.4,41.42-12.4s33.43,4.85,45.1,12.99l3.95,2.76-9.46,22.3-5.94-3.86c-9.94-6.47-22.21-10.18-33.66-10.18-18.82,0-29.61,6.73-29.61,18.47s12.35,15.49,32.49,20.41c22.42,5.47,50.33,12.29,50.33,43.19,0,12.05-5.1,22.84-14.37,30.38-9.86,8.02-24.29,12.26-41.72,12.26Zm-42.61-24.77c9.73,7.81,26.2,12.88,42.61,12.88,27.27,0,44.21-11.79,44.21-30.76,0-20.07-16.34-25.56-41.27-31.65-19.48-4.75-41.55-10.14-41.55-31.95,0-14.67,10.9-30.35,41.49-30.35,11.42,0,23.5,3.07,34.06,8.56l.2-.46c-9.41-5.21-22.08-8.34-34.25-8.34-27.33,0-43.64,11.57-43.64,30.96,0,20.54,16.43,26.08,41.5,32.19,19.37,4.72,41.32,10.06,41.32,31.8,0,8.77-3.93,16.47-11.06,21.68-7.34,5.37-17.77,8.09-31,8.09-15.32,0-31.15-4.95-42.46-12.97l-.16.31Z"/></g></g></g></g></svg>'''

LOGO_LIGHT = '''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 841.89 595.28"><defs><linearGradient id="openms-brand-light" x1="44.08" y1="305.27" x2="811.73" y2="305.27" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#ffb401"/><stop offset="0" stop-color="#ffb201"/><stop offset=".05" stop-color="#ff9701"/><stop offset=".11" stop-color="#ff8401"/><stop offset=".16" stop-color="#ff7901"/><stop offset=".22" stop-color="#ff7501"/><stop offset=".54" stop-color="#ff03cb"/><stop offset=".77" stop-color="#b503ff"/><stop offset=".91" stop-color="#3157e9"/></linearGradient></defs><g><path fill="url(#openms-brand-light)" d="m66.73,375.03h-22.65v-72.54h22.66v72.54h-.01Zm37.41-72.54h-22.65v107.23h22.66v-107.23h0Zm37.41,0h-22.65v162.9h22.66v-162.9h0Zm37.41,0h-22.66v84.77h22.66v-84.77Zm94.61,0h-22.66v46.45h22.66v-46.45Zm37.4,0h-22.66v133.17h22.66v-133.17Zm37.41,0h-22.66v66.86h22.66v-66.86Zm82.38,0h-22.66v92.91h22.66v-92.91Zm37.41,0h-22.66v122.17h22.66v-122.17Zm37.41,0h-22.66v151.52h22.66v-151.52Zm93.77-103.03h-22.66v103.03h22.66v-103.03Zm37.41,63.2h-22.66v39.83h22.66v-39.83h0Zm62.74-63.2h-22.66v103.03h22.66v-103.03Zm37.41-54.31h-22.66v157.33h22.66v-157.33Zm37.41,90.36h-22.66v66.98h22.66v-66.98Zm37.41,27.15h-22.66v39.83h22.66v-39.83Z"/><g><g><g><path fill="#231f20" d="m38.31,208.47c0-39.2,29.98-68.41,70.72-68.41s70.52,29.02,70.52,68.41-30.17,68.41-70.52,68.41c-40.74-.01-70.72-29.22-70.72-68.41Zm127.02,0c0-32.09-24.02-55.73-56.3-55.73s-56.69,23.64-56.69,55.73,24.21,55.73,56.69,55.73c32.28-.01,56.3-23.65,56.3-55.73Z"/><path fill="#231f20" d="m109.03,282.82c-21.23,0-40.68-7.53-54.77-21.19-14.11-13.68-21.89-32.56-21.89-53.16s7.77-39.49,21.89-53.17c14.09-13.66,33.54-21.18,54.77-21.18,43.59,0,76.46,31.96,76.46,74.35s-32.87,74.35-76.46,74.35Zm0-136.82c-37.54,0-64.78,26.27-64.78,62.47s27.24,62.46,64.78,62.47c17.99,0,34.42-6.31,46.26-17.76,11.81-11.43,18.32-27.31,18.32-44.71s-6.51-33.28-18.32-44.71c-11.84-11.45-28.27-17.76-46.26-17.76Zm0,124.14c-35.71,0-62.63-26.51-62.63-61.67s26.93-61.67,62.63-61.67,62.24,26.51,62.24,61.67-26.76,61.66-62.24,61.67Zm0-111.46c-29.41,0-50.75,20.94-50.75,49.79s21.34,49.79,50.75,49.79c29.18,0,50.36-20.95,50.36-49.79s-21.18-49.79-50.36-49.79Z"/></g><g><path fill="#231f20" d="m310.99,225.18c0,30.75-21.52,51.5-50.35,51.5-16.14,0-29.98-6.92-38.43-19.99v56.31h-13.64v-138.36h13.07v19.99c8.26-13.45,22.29-20.76,39.01-20.76,28.82,0,50.34,20.76,50.34,51.31Zm-13.64,0c0-23.44-16.33-39.39-37.66-39.39s-37.66,15.95-37.66,39.39,16.14,39.39,37.66,39.39,37.66-15.75,37.66-39.39Z"/><path fill="#231f20" d="m228.15,318.94h-25.52v-150.24h24.95v10.31c8.93-7.16,20.38-11.08,33.07-11.08,32.61,0,56.28,24.08,56.28,57.25s-23.67,57.44-56.29,57.44c-12.55,0-23.68-3.7-32.49-10.64v46.96Zm-13.64-11.88h1.76v-70.5l1.7,2.63c-1.23-4.36-1.88-9.06-1.88-14.01,0-4.43.52-8.66,1.51-12.62l-1.9,3.09v-35.07h-1.19v126.48Zm35.68-37.5c3.3.78,6.8,1.17,10.45,1.17,26.15,0,44.41-18.73,44.41-45.56s-18.26-45.37-44.4-45.37c-.87,0-1.73.02-2.59.07.54-.02,1.08-.03,1.63-.03,25.26,0,43.6,19.06,43.6,45.33s-18.34,45.33-43.6,45.33c-3.29,0-6.47-.32-9.5-.95Zm9.5-77.83c-18.68,0-31.72,13.75-31.72,33.45s13.04,33.45,31.72,33.45,31.72-13.75,31.72-33.45-13.04-33.45-31.72-33.45Z"/></g><g><path fill="#231f20" d="m413.03,251.32l7.69,8.84c-9.03,10.76-22.87,16.52-38.82,16.52-31.51,0-53.23-21.52-53.23-51.5s20.95-51.31,49.97-51.31c27.09,0,47.46,19.79,48.42,48.23l-83.01,16.14c5,16.34,19.22,26.33,38.05,26.33,12.48,0,23.44-4.41,30.93-13.25Zm-71.1-27.1c0,1.54,0,2.88.19,4.23l71.29-13.84c-2.88-16.53-16.14-29.02-34.78-29.02-21.52.01-36.7,15.76-36.7,38.63Z"/><path fill="#231f20" d="m381.9,282.62c-16.74,0-31.86-5.75-42.58-16.19-10.7-10.43-16.59-25.07-16.59-41.25,0-33.17,23.51-57.25,55.91-57.25,30.44,0,53.3,22.7,54.36,53.97l.17,5.06-80.83,15.72c5.58,10.1,16.29,15.95,29.76,15.95,11.09,0,20.22-3.86,26.4-11.15l4.47-5.28,15.56,17.89-3.26,3.89c-10.09,12.02-25.49,18.64-43.37,18.64Zm-16.99-100.9c-18.36,5.39-30.3,21.77-30.3,43.46,0,26.82,19.45,45.56,47.29,45.56,11.65,0,21.89-3.39,29.49-9.67-7.89,6.13-18.02,9.44-29.29,9.44-21.21,0-37.97-11.7-43.73-30.53l-1.93-6.31.41-.08-.61-4.31c-.25-1.76-.25-3.36-.25-5.06,0-12.57,4.23-23.93,11.92-31.99,4.66-4.88,10.47-8.45,17-10.51Zm13.72,9.81c-17.45,0-29.47,11.83-30.66,29.73l58.09-11.28c-4.18-11.38-14.43-18.46-27.42-18.46Zm17.76-8.17c11.89,5.37,20.43,16.21,22.87,30.23l.67,3.84.79-.15c-2.04-15.91-11.12-28.19-24.33-33.92Z"/></g><g><path fill="#231f20" d="m547.93,217.11v79.82h-13.64v-78.47c0-21.33-11.15-32.28-30.36-32.28-21.72,0-35.36,13.45-35.36,36.51v53.04h-13.64v-101.09h13.07v18.64c7.3-12.3,20.95-19.41,38.43-19.41,24.59,0,41.5,14.22,41.5,43.24Z"/><path fill="#231f20" d="m553.87,302.49h-25.52v-84.03c0-17.72-7.99-26.34-24.42-26.34-18.7,0-29.42,11.14-29.42,30.57v58.98h-25.52v-112.97h24.95v9.23c8.58-6.47,19.8-10,32.49-10,29.71,0,47.44,18.39,47.44,49.18v85.38Zm-13.64-11.5h1.76v-73.88c0-24.05-12.63-37.3-35.56-37.3-3.51,0-6.84.31-9.96.93,2.38-.33,4.87-.5,7.46-.5,23.07,0,36.3,13.93,36.3,38.22v72.53Zm-79.36-21.2h1.76v-47.1c0-3.59.3-7,.88-10.2l-1.45,2.44v-34.35h-1.19v89.21Z"/></g></g><g><g><path fill="#231f20" d="m674.02,328.42v134.51h-13.64v-107.61l-52.84,90.51h-6.73l-52.84-89.94v107.04h-13.64v-134.51h15.79l54.35,99.74,55.19-99.74h14.36Z"/><path fill="#231f20" d="m679.96,468.87h-25.52v-91.59l-43.49,74.49h-13.54l-43.5-74.04v91.14h-25.52v-146.39h25.25l50.87,93.34,51.65-93.34h23.8v146.39Zm-13.64-11.88h1.76v-122.63h-1.76v122.63Zm-126.05,0h1.76v-122.63h-1.76v122.63Zm1.94-122.63l60.44,102.88-56.06-102.88h-4.38Zm120.95,0l-46.79,84.56,49.37-84.56h-2.58Z"/></g><g><path fill="#231f20" d="m704.96,446.6l5.57-10.95c9.61,9.42,26.71,16.33,44.39,16.33,25.17,0,36.12-10.57,36.12-23.83,0-36.9-82.82-14.22-82.82-63.99,0-19.79,15.37-36.9,49.58-36.9,15.18,0,30.94,4.42,41.7,11.92l-4.81,11.34c-11.53-7.5-24.98-11.14-36.9-11.14-24.6,0-35.55,10.95-35.55,24.41,0,36.9,82.82,14.6,82.82,63.6,0,19.79-15.76,36.7-50.15,36.7-20.17,0-39.96-7.12-49.95-17.49Z"/><path fill="#231f20" d="m754.91,470.03c-21.64,0-42.93-7.58-54.23-19.31l-2.93-3.04,11.16-21.94,5.78,5.67c9.07,8.89,24.86,14.63,40.23,14.63,19.18,0,30.18-6.52,30.18-17.89s-10.33-14.92-32.25-20.26c-22.53-5.49-50.57-12.32-50.57-43.73,0-12.07,5.01-22.88,14.1-30.44,9.76-8.11,24.08-12.4,41.42-12.4s33.43,4.85,45.1,12.99l3.95,2.76-9.46,22.3-5.94-3.86c-9.94-6.47-22.21-10.18-33.66-10.18-18.82,0-29.61,6.73-29.61,18.47s12.35,15.49,32.49,20.41c22.42,5.47,50.33,12.29,50.33,43.19,0,12.05-5.1,22.84-14.37,30.38-9.86,8.02-24.29,12.26-41.72,12.26Zm-42.61-24.77c9.73,7.81,26.2,12.88,42.61,12.88,27.27,0,44.21-11.79,44.21-30.76,0-20.07-16.34-25.56-41.27-31.65-19.48-4.75-41.55-10.14-41.55-31.95,0-14.67,10.9-30.35,41.49-30.35,11.42,0,23.5,3.07,34.06,8.56l.2-.46c-9.41-5.21-22.08-8.34-34.25-8.34-27.33,0-43.64,11.57-43.64,30.96,0,20.54,16.43,26.08,41.5,32.19,19.37,4.72,41.32,10.06,41.32,31.8,0,8.77-3.93,16.47-11.06,21.68-7.34,5.37-17.77,8.09-31,8.09-15.32,0-31.15-4.95-42.46-12.97l-.16.31Z"/></g></g></g></g></svg>'''


# ---------------------------------------------------------------------------
# metric registry
#
# Presentation only: the registry decides order and labels, never values. Each
# entry names a metric key written by one of the runners/normalizers and says
# what it counts, so a reader does not need the JSON schema.
#
#   target_psms_at_1pct_fdr   ProSE benchmark (PyOpenMS search + Percolator)
#   psms_total                ProSE benchmark, all q-values
#   identified_features       OpenSwath DIA benchmark (q-value filtered)
#   identified_peptides       OpenSwath DIA benchmark (distinct peptides)
#   target_peptides_at_1pct   ProSE benchmark
#   identified_proteins       OpenSwath DIA benchmark
#   quantified_precursors     ProteoBench scorer reference results (not OpenMS)
#
# One small table, and the only place a metric is described. Charts, latest
# cards, table columns and the reference table are all built from it, so a new
# metric needs one entry here plus one line in the script that records it.
#
#   key      field name in the result JSON
#   source   "metrics" (metrics.<key>) or "performance" (performance.<key>)
#   label    human-readable name
#   unit     printed with the value; empty for a bare count or ratio
#   better   "higher" or "lower"
#   fmt      how to print it: count, seconds, gb or ratio
#   about    one sentence saying what the number is
#   zero_base  start the y axis at 0 (costs and ratios)
#
# A metric is a metric here: whether a value measures identification,
# quantification, runtime or memory only decides which script writes it. A
# series plots one chart per metric it records, so two definitions are never
# drawn as one line.
# ---------------------------------------------------------------------------

METRICS = (
    {"key": "target_psms_at_1pct_fdr", "label": "PSMs @ 1% FDR", "unit": "",
     "better": "higher", "fmt": "count",
     "about": "target PSMs passing a 1% FDR threshold"},
    {"key": "psms_total", "label": "PSMs scored (all q)", "unit": "",
     "better": "higher", "fmt": "count",
     "about": "PSMs scored, before any FDR threshold"},
    {"key": "identified_features", "label": "Identified features", "unit": "",
     "better": "higher", "fmt": "count",
     "about": "DIA features passing the benchmark's q-value filter"},
    {"key": "identified_peptides", "label": "Identified peptides", "unit": "",
     "better": "higher", "fmt": "count",
     "about": "distinct peptides identified by the workflow"},
    {"key": "target_peptides_at_1pct_fdr", "label": "Peptides @ 1% FDR",
     "unit": "", "better": "higher", "fmt": "count",
     "about": "target peptides passing a 1% FDR threshold"},
    {"key": "identified_proteins", "label": "Identified proteins", "unit": "",
     "better": "higher", "fmt": "count",
     "about": "distinct proteins identified by the workflow"},
    {"key": "quantified_precursors", "label": "Quantified precursors",
     "unit": "", "better": "higher", "fmt": "count",
     "about": "precursors quantified by the ProteoBench scorer"},
    {"key": "median_abs_epsilon", "label": "Median |log2 error|", "unit": "",
     "better": "lower", "fmt": "ratio", "zero_base": True,
     "about": "median absolute log2 error over quantified precursors"},
    {"key": "mean_abs_epsilon", "label": "Mean |log2 error|", "unit": "",
     "better": "lower", "fmt": "ratio", "zero_base": True,
     "about": "mean absolute log2 error over quantified precursors"},
    {"key": "cv_median", "label": "Median CV", "unit": "",
     "better": "lower", "fmt": "ratio", "zero_base": True,
     "about": "median coefficient of variation over replicates"},
    {"key": "roc_auc", "label": "ROC AUC", "unit": "",
     "better": "higher", "fmt": "ratio",
     "about": "ROC AUC of the quantification at 1% FDR"},
    {"key": "wall_time_s", "label": "Runtime", "unit": "s",
     "source": "performance", "better": "lower", "fmt": "seconds",
     "zero_base": True, "about": "wall time of the whole benchmark run"},
    {"key": "peak_rss_kb", "label": "Peak RSS", "unit": "GB",
     "source": "performance", "better": "lower", "fmt": "gb",
     "zero_base": True, "about": "peak resident memory of the run"},
)


# ---------------------------------------------------------------------------
# small formatting helpers
# ---------------------------------------------------------------------------

def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _fmt_count(value):
    if value is None:
        return "not recorded"
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.3f}"
    return f"{int(value):,}"


def fmt_duration(seconds):
    """123.0 -> '2m 03s', 4581 -> '1h 16m 21s', 0.9 -> '0.9s'."""
    return rg.fmt_seconds(seconds)


def short_date(stamp):
    """A run date for an axis label: 'Oct 28' (never a locale-dependent form)."""
    return f"{stamp.strftime('%b')} {stamp.day}"


def full_date(stamp):
    return stamp.strftime("%Y-%m-%d %H:%M UTC")


def parse_run_at(value):
    """Aware datetime for an ISO-8601 run_at, or None when unusable."""
    if not value:
        return None
    try:
        stamp = _dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=_dt.timezone.utc)
    return stamp.astimezone(_dt.timezone.utc)


def commit_html(result):
    sha = rg._software_version(result)
    if not sha or sha == "unknown":
        return '<span class="missing">not recorded</span>'
    text = rg.short_sha(str(sha))
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", str(sha)):
        return (f'<a class="mono" href="https://github.com/OpenMS/OpenMS/commit/'
                f'{html.escape(str(sha))}">{html.escape(text)}</a>')
    return f'<span class="mono">{html.escape(text)}</span>'


def _chip(text, cls):
    return f'<span class="chip {cls}">{html.escape(str(text))}</span>'


def _verdict_chip(result):
    verdict = rg._verdict(result)
    # The verdict chip reads in capitals: a lowercase word with a descender ("pass")
    # sits below the pill's centre, and capitals have no descender.
    return _chip(verdict, f"{rg.status_class(verdict)} verdict")


def _runtime_chip(result):
    source = rg._runtime_source(result)
    cls = "runtime-package" if source == "package" else "runtime-source"
    return _chip(source.upper(), cls)


# ---------------------------------------------------------------------------
# series model
# ---------------------------------------------------------------------------

def config_signature(result):
    """Stable text for a run's benchmark configuration.

    Runs with different configuration values are different series: comparing
    a run with MS2Rescore on against one with it off would plot two different
    definitions of the same metric as one trend.
    """
    configuration = rg._configuration(result) or {}
    if not configuration:
        return ""
    return json.dumps(configuration, sort_keys=True, default=str)


def series_key(result):
    """(benchmark, dataset, runtime source, configuration)."""
    return (rg._benchmark_name(result) or "unknown",
            rg._dataset(result) or "unknown",
            rg._runtime_source(result) or "source",
            config_signature(result))


def is_smoke(result):
    """True for smoke-test fixtures, which are not full-size datasets."""
    bench = str(rg._benchmark_name(result) or "").lower()
    dataset = str(rg._dataset(result) or "").lower()
    return bench == "smoke" or "fixture" in dataset or "smoke" in dataset


def dataset_head(dataset):
    """Short dataset identifier: the part before a parenthetical description."""
    text = str(dataset or "unknown").strip()
    head = text.split("(", 1)[0].strip()
    return head or text


def dataset_id(result):
    """dataset_head() of a run's identity.dataset."""
    return dataset_head(rg._dataset(result))


def _metric_value(result, name):
    """A metric from metrics[], or a performance scalar for 'perf:-names'."""
    value = (rg._metrics(result) or {}).get(name)
    if _is_number(value):
        return value
    return None


def _perf_value(result, name):
    """A recorded performance scalar, or None.

    Zero is not a measurement here: the v1 promotion fills wall time and peak
    RSS with 0 for results that never measured them (tool reference results),
    so 0 means "not recorded" and must not render as '0.0s' or '0.00 GB'.
    """
    value = (rg._performance(result) or {}).get(name)
    return value if _is_number(value) and value > 0 else None


def metric_value(result, spec):
    """The recorded value of one metric definition, or None when not stored."""
    if spec.get("source") == "performance":
        return _perf_value(result, spec["key"])
    return _metric_value(result, spec["key"])


def _display_number(spec, value):
    """Stored value -> the number the page shows (peak RSS is stored in KiB)."""
    if spec["fmt"] == "gb":
        return value * 1024 / 1e9
    return value


def _fmt_metric(spec, value):
    """Print one already-converted metric value in its own format."""
    if spec["fmt"] == "count":
        return _fmt_count(value)
    if spec["fmt"] == "seconds":
        return fmt_duration(value)
    if spec["fmt"] == "gb":
        return f"{value:.2f} GB"
    return f"{value:,.3f}"


def metric_text(spec, raw_value):
    """The display text for a raw stored value."""
    return _fmt_metric(spec, _display_number(spec, raw_value))


def metric_title(spec):
    """Chart, card and column label: the name, plus its unit when it has one."""
    return f'{spec["label"]} ({spec["unit"]})' if spec["unit"] else spec["label"]


def _series_metrics(runs):
    """The metrics any run of a series records, in definition order."""
    return [spec for spec in METRICS
            if any(metric_value(run, spec) is not None for run in runs)]


def _recorded_count(runs, spec):
    """How many of these runs record this metric."""
    return sum(1 for run in runs if metric_value(run, spec) is not None)


def _sorted_runs(runs):
    """Runs oldest first; undated runs last (they cannot be ordered in time)."""
    dated = [r for r in runs if parse_run_at(rg._run_at(r)) is not None]
    undated = [r for r in runs if parse_run_at(rg._run_at(r)) is None]
    dated.sort(key=lambda r: (parse_run_at(rg._run_at(r)), rg._run_id(r)))
    undated.sort(key=lambda r: rg._run_id(r))
    return dated + undated


def build_series(openms_runs):
    """Group runs into dataset series.

    Returns a list of dicts sorted with real datasets first, then smoke
    fixtures; within each group by dataset name and runtime source.
    """
    groups = {}
    for run in openms_runs:
        groups.setdefault(series_key(run), []).append(run)

    series_list = []
    for key, runs in groups.items():
        ordered = _sorted_runs(runs)
        series_list.append({
            "key": key,
            "benchmark": key[0],
            "dataset": key[1],
            "runtime": key[2],
            "configuration": key[3],
            "runs": ordered,
            "metrics": _series_metrics(ordered),
            "smoke": all(is_smoke(r) for r in ordered),
        })

    series_list.sort(key=lambda s: (s["smoke"], s["dataset"].lower(),
                                    s["benchmark"].lower(), s["runtime"]))
    return series_list


def latest_run(series):
    """The newest dated run of a series, else its first undated run."""
    dated = [r for r in series["runs"] if parse_run_at(rg._run_at(r)) is not None]
    if dated:
        return dated[-1]
    return series["runs"][-1] if series["runs"] else None





# ---------------------------------------------------------------------------
# charts
# ---------------------------------------------------------------------------

_CH_W, _CH_H = 312, 232
_PAD_L, _PAD_R, _PAD_T, _PAD_B = 52, 12, 16, 34
#: Room one x-axis date needs, in viewBox units. Two labels closer than this
#: would print on top of each other.
_LABEL_MIN_GAP = 52
# Runs per dot in the summarised history view. A long history then reads as
# about twenty dots (111 runs -> 23 dots) instead of one dot per run.
_BUCKET = 5



def _chart_points(series, spec):
    """[{run, stamp, value, text}] for one metric, dated runs only."""
    points = []
    for run in series["runs"]:
        stamp = parse_run_at(rg._run_at(run))
        if stamp is None:
            continue
        raw = metric_value(run, spec)
        value = _display_number(spec, raw) if raw is not None else None
        text = _fmt_metric(spec, value) if value is not None else "not recorded"
        points.append({"run": run, "stamp": stamp, "value": value, "text": text})
    return points


def _nice_ticks(lo, hi, zero_base=False, count=5, integer=False):
    """Round axis ticks covering [lo, hi] (1/2/2.5/5 * 10^n steps).

    Round labels matter here: a linear split of a narrow range prints the same
    rounded number on every tick and hides the shape of the series.
    """
    if zero_base:
        lo = 0.0
    if hi <= lo:
        # A constant series would sit on the axis edge; give it room around
        # its own value so the line is visibly a line, not the frame.
        pad = abs(lo) * 0.15 or 1.0
        lo = max(0.0, lo - pad)
        hi = hi + pad
    else:
        hi = hi + (hi - lo) * 0.08
    span = hi - lo
    raw = span / (count - 1)
    magnitude = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1.0
    step = magnitude
    for factor in (1.0, 2.0, 2.5, 5.0, 10.0):
        step = factor * magnitude
        if step >= raw:
            break
    if integer and step < 1.0:
        step = 1.0  # count metrics: a fractional tick would print twice
    start = math.floor(lo / step) * step
    end = math.ceil(hi / step) * step
    ticks = []
    value = start
    while value <= end + step * 1e-6 and len(ticks) < 8:
        ticks.append(round(value, 10))
        value += step
    return ticks or [lo, hi]


def _axis_fmt(spec):
    """How one metric's axis ticks are printed."""
    if spec["fmt"] == "seconds":
        return fmt_duration
    if spec["fmt"] == "gb":
        return lambda value: f"{value:.2f}"
    if spec["fmt"] == "ratio":
        # Three decimals: a 0.02 step keeps its digits instead of printing the
        # same label twice.
        return lambda value: f"{value:.3f}"

    def count_fmt(value):
        if value >= 1_000_000:
            return f"{value / 1e6:.1f}M"
        if value >= 10_000:
            return f"{value / 1e3:.0f}k"
        return f"{value:,.0f}"
    return count_fmt


def _delta(previous, current, higher_is_better):
    """(text, css class) describing the change between two recorded values."""
    if previous is None or current is None or previous == 0:
        return "", ""
    change = (current - previous) / abs(previous) * 100.0
    if abs(change) < 0.5:
        return "no change", "flat"
    worse = (change < 0) if higher_is_better else (change > 0)
    arrow = "▲" if change > 0 else "▼"
    return f"{arrow} {abs(change):.1f}% vs previous run", ("warn" if worse else "good")


def _tooltip_attrs(point, series, metric_label):
    run = point["run"]
    configuration = series["configuration"] or "{}"
    spoken = (f'{metric_label} {point["text"]}, '
              f'{full_date(point["stamp"])}, run {rg._run_id(run)}, '
              f'status {rg._verdict(run)}')
    return (
        f' role="img" aria-label="{html.escape(spoken, quote=True)}"'
        f' data-dataset="{html.escape(series["dataset"], quote=True)}"'
        f' data-metric="{html.escape(metric_label, quote=True)}"'
        f' data-value="{html.escape(point["text"], quote=True)}"'
        f' data-when="{html.escape(full_date(point["stamp"]), quote=True)}"'
        f' data-sha="{html.escape(str(rg._software_version(run)), quote=True)}"'
        f' data-run="{html.escape(str(rg._run_id(run)), quote=True)}"'
        f' data-config="{html.escape(configuration, quote=True)}"'
        f' data-status="{html.escape(str(rg._verdict(run)), quote=True)}"'
    )


def _cluster_markup(points, x_at, y_at, spec, series, title):
    """One dot per _BUCKET consecutive runs, for the summarised history view.

    Each dot is the middle value of its group, so one bad night still lifts
    or lowers a dot. The group keeps its own tooltip target with the count,
    the date span and the value range, and the keyboard reaches it too.
    """
    valued = [(index, point) for index, point in enumerate(points)
              if point["value"] is not None]
    if len(valued) <= _BUCKET:
        return []
    fmt = _axis_fmt(spec)
    coords = []
    hits = []
    dots = []
    for start in range(0, len(valued), _BUCKET):
        group = valued[start:start + _BUCKET]
        values = [point["value"] for _, point in group]
        middle = statistics.median(values)
        x = sum(x_at(index) for index, _ in group) / len(group)
        y = y_at(middle)
        coords.append(f"{x:.1f},{y:.1f}")
        first, last = group[0][1]["stamp"], group[-1][1]["stamp"]
        first_day, last_day = short_date(first), short_date(last)
        span = (first_day if first_day == last_day
                else f"{first_day} \u2013 {last_day}")
        spread = f"{fmt(min(values))} \u2013 {fmt(max(values))}"
        spoken = (f"{title}: middle of {len(group)} runs on {fmt(middle)}, "
                  f"{span}")
        hits.append(
            f'<circle class="cluster-hit" cx="{x:.1f}" cy="{y:.1f}" r="11" '
            f'tabindex="0" role="img" '
            f'aria-label="{html.escape(spoken, quote=True)}" '
            f'data-dataset="{html.escape(series["dataset"], quote=True)}" '
            f'data-metric="{html.escape(title, quote=True)}" '
            f'data-count="{len(group)}" '
            f'data-value="{html.escape(fmt(middle), quote=True)}" '
            f'data-span="{html.escape(span, quote=True)}" '
            f'data-range="{html.escape(spread, quote=True)}"/>')
        dots.append(f'<circle class="cluster-dot" cx="{x:.1f}" '
                    f'cy="{y:.1f}" r="4.4" aria-hidden="true"/>')
    return (['<g class="summarised">',
             f'<polyline class="series-line" points="{" ".join(coords)}"/>']
            + hits + dots + ['</g>'])


def svg_chart(series, spec):
    """One time-series chart for one metric; an explanatory panel when empty."""
    points = _chart_points(series, spec)
    values = [p for p in points if p["value"] is not None]
    title = metric_title(spec)
    metric_note = spec.get("about", "")

    if not values:
        return f"""
        <figure class="chart">
          <figcaption><span class="chart-title">{html.escape(title)}</span></figcaption>
          <div class="chart-empty">
            <p><strong>Not recorded</strong></p>
            <p>No run in this series stores this measurement.</p>
          </div>
        </figure>"""

    stamps = [p["stamp"] for p in points]
    use_time = len({s for s in stamps}) > 1
    if use_time:
        epochs = [s.timestamp() for s in stamps]
        x_lo, x_hi = min(epochs), max(epochs)
    else:
        x_lo, x_hi = 0.0, 1.0

    def x_at(index):
        if use_time:
            position = (points[index]["stamp"].timestamp() - x_lo) / (x_hi - x_lo)
        elif len(points) > 1:
            position = index / (len(points) - 1)
        else:
            position = 0.5
        return _PAD_L + position * (_CH_W - _PAD_L - _PAD_R)

    numbers = [p["value"] for p in values]
    lo, hi = min(numbers), max(numbers)
    zero_base = bool(spec.get("zero_base"))
    if zero_base:
        lo = 0.0
    ticks = _nice_ticks(lo, hi, zero_base=zero_base,
                        integer=spec["fmt"] == "count")
    lo, hi = ticks[0], ticks[-1]
    plot_h = _CH_H - _PAD_T - _PAD_B

    def y_at(value):
        return _PAD_T + (hi - value) / (hi - lo) * plot_h

    axis_fmt = _axis_fmt(spec)
    parts = [
        f'<svg class="plot" viewBox="0 0 {_CH_W} {_CH_H}" '
        f'preserveAspectRatio="xMidYMid meet" role="img" '
        f'aria-label="{html.escape(title)} over {len(values)} run(s)">'
    ]
    for value in ticks:
        y = y_at(value)
        parts.append(f'<line class="grid" x1="{_PAD_L}" y1="{y:.1f}" '
                     f'x2="{_CH_W - _PAD_R}" y2="{y:.1f}"/>')
        parts.append(f'<text class="axis-y" x="{_PAD_L - 8}" y="{y + 3.5:.1f}" '
                     f'text-anchor="end">{html.escape(axis_fmt(value))}</text>')

    segment = []
    segments = []
    for index, point in enumerate(points):
        if point["value"] is None:
            if segment:
                segments.append(segment)
            segment = []
        else:
            segment.append((index, point["value"]))
    if segment:
        segments.append(segment)
    run_parts = []
    for segment in segments:
        if len(segment) < 2:
            continue
        coords = " ".join(f"{x_at(i):.1f},{y_at(v):.1f}" for i, v in segment)
        run_parts.append(f'<polyline class="series-line" points="{coords}"/>')

    # A dot on every run, as the Sage page draws its points. A wide, invisible
    # target under it carries the tooltip and a spoken label, so a pointer and
    # the keyboard reach the point even when it sits on a crowded line.
    for index, point in enumerate(points):
        if point["value"] is None:
            continue
        attrs = _tooltip_attrs(point, series, title)
        x, y = x_at(index), y_at(point["value"])
        run_parts.append(f'<circle class="series-hit" cx="{x:.1f}" '
                         f'cy="{y:.1f}" r="9" tabindex="0"{attrs}/>')
        run_parts.append(f'<circle class="series-dot" cx="{x:.1f}" '
                         f'cy="{y:.1f}" r="3.4" aria-hidden="true"/>')
    parts.append('<g class="every-run">' + "".join(run_parts) + '</g>')
    parts.extend(_cluster_markup(points, x_at, y_at, spec, series, title))

    # Keep the first and the last date, and the middle one only when it has
    # room: on a short series the three labels would overlap and become
    # unreadable.
    labelled = []
    for index in (0, len(points) - 1, len(points) // 2):
        if index in labelled:
            continue
        if any(abs(x_at(index) - x_at(kept)) < _LABEL_MIN_GAP
               for kept in labelled):
            continue
        labelled.append(index)
    for index in sorted(labelled):
        anchor = "start" if index == 0 else ("end" if index == len(points) - 1 else "middle")
        parts.append(
            f'<text class="axis-x" x="{x_at(index):.1f}" y="{_CH_H - 14}" '
            f'text-anchor="{anchor}">{html.escape(short_date(points[index]["stamp"]))}</text>'
        )
    parts.append("</svg>")

    previous = values[-2]["value"] if len(values) > 1 else None
    delta_text, delta_class = _delta(previous, values[-1]["value"],
                                     spec["better"] == "higher")
    delta_html = (f'<span class="delta {delta_class}">{html.escape(delta_text)}</span>'
                  if delta_text else '<span class="delta flat">single run</span>')
    note = (f'<p class="chart-note">{html.escape(metric_note)}.</p>'
            if metric_note else "")
    return f"""
        <figure class="chart">
          <figcaption><span class="chart-title">{html.escape(title)}</span></figcaption>
          {''.join(parts)}
          <p class="chart-latest">latest <b>{html.escape(values[-1]["text"])}</b>
            {delta_html}</p>
        </figure>"""


def _history_block(series):
    esc = html.escape
    dated = [r for r in series["runs"] if parse_run_at(rg._run_at(r)) is not None]
    undated = len(series["runs"]) - len(dated)
    charts = "".join(svg_chart(series, spec) for spec in series["metrics"])
    meta = [series["benchmark"], series["runtime"]]
    if series["configuration"] and series["configuration"] != "null":
        meta.append(f"config {series['configuration']}")
    notes = []
    if undated:
        notes.append(f"{undated} run(s) without a usable timestamp are left out "
                     "of these charts and listed in the table.")
    measured = [spec for spec in series["metrics"]
                if spec.get("source") != "performance"]
    if not measured:
        notes.append("This benchmark records no identification or "
                     "quantification metric in its result JSON, so only runtime "
                     "and memory are shown.")
    else:
        for spec in measured:
            recorded = _recorded_count(dated, spec)
            if recorded < len(dated):
                notes.append(f"{recorded} of {len(dated)} runs record "
                             f"{esc(spec['label'])}; the rest stay gaps.")
    if len(dated) < 2:
        notes.append("One dated run so far: a trend needs at least two runs.")
    first = parse_run_at(rg._run_at(dated[0])) if dated else None
    last = parse_run_at(rg._run_at(dated[-1])) if dated else None
    span = (f"{esc(short_date(first))} – {esc(short_date(last))} "
            f"({first.year})" if first and last else "no dated runs")
    meta.append(span)
    meta.append(f"{len(dated)} run(s)")
    meta_html = '<span class="sep">&middot;</span>'.join(esc(part) for part in meta)
    return f"""
      <section class="dataset-series" id="series-{esc(series_anchor(series), quote=True)}">
        <header class="series-head">
          <h3>{esc(dataset_head(series["dataset"]))}
            <span class="series-desc">{esc(_dataset_suffix(series))}</span></h3>
          <p class="series-meta">{meta_html}</p>
        </header>
        <div class="chart-row">{charts}</div>
        {''.join(f'<p class="series-note">{n}</p>' for n in notes)}
      </section>"""


def series_anchor(series):
    """Deterministic HTML id for a series (stable between runs)."""
    slug = re.sub(r"[^a-z0-9]+", "-",
                  f"{series['benchmark']}-{series['dataset']}-{series['runtime']}".lower())
    return slug.strip("-")[:80]


def _dataset_suffix(series):
    """The descriptive part of a dataset name, e.g. '(DIA, 7 peptides, ...)'."""
    dataset = series["dataset"]
    if "(" in dataset:
        return "· " + dataset.split("(", 1)[1].rstrip(")").strip()
    return ""


# ---------------------------------------------------------------------------
# Latest cards
# ---------------------------------------------------------------------------

def _metric_cell(label, value_html, kind=""):
    return (f'<div class="metric{kind}"><span class="metric-label">{html.escape(label)}</span>'
            f'<span class="metric-value">{value_html}</span></div>')


def _latest_card(series):
    esc = html.escape
    run = latest_run(series)
    if run is None:
        return ""
    # One cell per metric this series records: no identification-specific
    # cells, and a metric the run does not store is simply absent.
    cells = []
    for spec in series["metrics"]:
        value = metric_value(run, spec)
        if value is None:
            continue
        cells.append(_metric_cell(metric_title(spec),
                                  esc(metric_text(spec, value))))
    cells.append(_metric_cell("Status", _verdict_chip(run), " metric-status"))
    stamp = parse_run_at(rg._run_at(run))
    when = full_date(stamp) if stamp else "date not recorded"
    context = [series["benchmark"], series["runtime"]]
    context_html = (' <span class="sep">&middot;</span> ').join(
        [esc(series["benchmark"]), _runtime_chip(run)])
    run_line = f"{esc(when)} &middot; run {esc(str(rg._run_id(run)))}"
    package = (rg._identity(run).get("runtime", {}) or {}).get("package") or {}
    if series["runtime"] == "package" and package.get("filename"):
        run_line += f" &middot; {esc(str(package['filename']))}"
    return f"""
      <article class="card latest-card" data-dataset="{esc(series["dataset"], quote=True)}">
        <div class="card-top">
          <span class="card-id">{esc(dataset_id(run))}</span>
          <span class="card-desc">{esc(_dataset_suffix(series).lstrip("· "))}</span>
        </div>
        <p class="card-commit"><span class="commit-chip">{commit_html(run)}</span></p>
        <p class="card-context">{context_html}</p>
        <div class="metrics">{''.join(cells)}</div>
        <p class="card-run">{run_line}</p>
      </article>"""


# ---------------------------------------------------------------------------
# Table
# ---------------------------------------------------------------------------

def _table_entries(openms_runs, tool_results):
    """[(kind, result)] newest first; undated rows last."""
    entries = [("run", r) for r in openms_runs] + [("reference", t) for t in tool_results]

    def key(item):
        stamp = parse_run_at(rg._run_at(item[1]))
        return (stamp is None, -(stamp.timestamp() if stamp else 0.0),
                str(rg._run_id(item[1])))

    entries.sort(key=key)
    return entries


def dataset_desc(dataset):
    """The descriptive text inside a dataset name, without parentheses."""
    text = str(dataset or "")
    if "(" in text:
        return text.split("(", 1)[1].rstrip(")").strip()
    return ""


def _dataset_cell(entry, runtime):
    """Two-line dataset cell: bold ID, then a muted description line."""
    dataset = rg._dataset(entry)
    description = dataset_desc(dataset)
    tag = "reference result" if runtime == "reference" else runtime
    line = " · ".join(part for part in (description, tag) if part)
    return (f'<td><span class="ds-id">{html.escape(dataset_head(dataset))}</span>'
            f'<span class="ds-desc">{html.escape(line)}</span></td>')


def _table_columns(entries):
    """The metrics at least one listed row records, in definition order."""
    return [spec for spec in METRICS
            if any(metric_value(entry, spec) is not None for entry in entries)]


def _sort_number(value):
    """A plain decimal string the table's numeric sort understands."""
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


def _metric_td(entry, spec):
    """One metric cell; a metric the row does not store is a dash, never 0."""
    value = metric_value(entry, spec)
    if value is None:
        return f'<td class="num" data-sort="">{_DASH}</td>'
    shown = _display_number(spec, value)
    return (f'<td class="num" data-sort="{_sort_number(shown)}">'
            f'{html.escape(_fmt_metric(spec, shown))}</td>')


def table_rows(entries, columns):
    rows = []
    for kind, entry in entries:
        stamp = parse_run_at(rg._run_at(entry))
        when = stamp.strftime("%Y-%m-%d %H:%M") if stamp else "date not recorded"
        when_sort = stamp.strftime("%Y-%m-%dT%H:%M") if stamp else ""
        runtime = rg._runtime_source(entry) if kind == "run" else "reference"
        # A reference result is not a benchmark run: it has no pass/fail
        # verdict, so the cell says so instead of inventing one.
        if kind == "reference":
            status_cell = '<span class="dim" title="not a benchmark run">—</span>'
        else:
            status_cell = _verdict_chip(entry)
        metric_cells = "".join(_metric_td(entry, spec) for spec in columns)
        rows.append(
            f'<tr data-dataset="{html.escape(str(rg._dataset(entry)), quote=True)}" '
            f'data-benchmark="{html.escape(str(rg._benchmark_name(entry)), quote=True)}" '
            f'data-runtime="{html.escape(runtime, quote=True)}" '
            f'data-date="{html.escape(when_sort, quote=True)}">'
            f'<td data-sort="{html.escape(when_sort, quote=True)}" class="nowrap">'
            f'{html.escape(when)}</td>'
            f'<td data-sort="{html.escape(str(rg._software_version(entry)), quote=True)}">'
            f'{commit_html(entry)}</td>'
            f'{_dataset_cell(entry, runtime)}'
            f'{metric_cells}'
            f'<td class="status-cell">{status_cell}</td>'
            f"</tr>"
        )
    return "".join(rows)


# ---------------------------------------------------------------------------
# Quantification
# ---------------------------------------------------------------------------

def load_external_quant(external_dir):
    """The stored ProteoBench submissions, grouped by software.

    One value per submission and parcel: ``median_abs_epsilon_global``, the
    median absolute log2 error the submission reports. These are the same
    vendored files ``benchmark/proteobench_compare.py`` reads. A missing folder,
    file or field adds nothing: the view never estimates a value.
    """
    groups = {}
    if not external_dir or not os.path.isdir(external_dir):
        return groups
    for path in sorted(glob.glob(os.path.join(external_dir, "*.json"))):
        try:
            with open(path, encoding="utf-8") as handle:
                submission = json.load(handle)
        except (OSError, ValueError):
            continue
        if not isinstance(submission, dict):
            continue
        software = str(submission.get("software_name") or "").strip()
        parcels = submission.get("results")
        if not software or not isinstance(parcels, dict):
            continue
        for parcel in parcels.values():
            if not isinstance(parcel, dict):
                continue
            value = parcel.get("median_abs_epsilon_global")
            if (isinstance(value, (int, float)) and not isinstance(value, bool)
                    and math.isfinite(value)):
                groups.setdefault(software, []).append(float(value))
    return groups


# The Sage box plot layout, in SVG units: an 820 wide view, the labels in the
# left 165 units, the plot over the next 565, one 46 unit row per box, a 26
# unit head and a 60 unit foot for the tick labels and the axis title.
_BOX_W = 820
_BOX_PLOT_L, _BOX_PLOT_W = 165, 565
_BOX_ROW, _BOX_LEAD, _BOX_FOOT = 46, 26, 60
_BOX_BAR = 20
_BOX_LABEL_X, _BOX_COUNT_X = 151, 742

#: The OpenMS logo gradient, left to right. One colour per row, as the Sage
#: benchmark page gives one colour per group; many rows take shades of it.
OPENMS_PALETTE = ("#ffb401", "#ff7501", "#ff03cb", "#b503ff", "#3157e9")


def _logo_colour(fraction):
    """One colour of the OpenMS logo gradient, at a place along it."""
    fraction = min(max(fraction, 0.0), 1.0)
    position = fraction * (len(OPENMS_PALETTE) - 1)
    index = min(int(position), len(OPENMS_PALETTE) - 2)
    part = position - index
    start = OPENMS_PALETTE[index].lstrip("#")
    end = OPENMS_PALETTE[index + 1].lstrip("#")
    mixed = []
    for offset in (0, 2, 4):
        low = int(start[offset:offset + 2], 16)
        high = int(end[offset:offset + 2], 16)
        mixed.append(round(low + (high - low) * part))
    return "#%02x%02x%02x" % tuple(mixed)


def _row_colours(count):
    """One distinct logo colour per row, spread along the gradient."""
    if count <= 1:
        return [_logo_colour(0.0)] * max(count, 0)
    return [_logo_colour(index / (count - 1)) for index in range(count)]


def _quartiles(values):
    """Minimum, first quartile, median, third quartile and maximum."""
    ordered = sorted(values)

    def at(fraction):
        position = (len(ordered) - 1) * fraction
        low = int(math.floor(position))
        high = min(low + 1, len(ordered) - 1)
        return ordered[low] + (ordered[high] - ordered[low]) * (position - low)

    return at(0.0), at(0.25), at(0.5), at(0.75), at(1.0)


def _tukey_whiskers(values, q1, q3):
    """The outermost stored value inside 1.5 times the interquartile range."""
    fence = (q3 - q1) * 1.5
    inside = [value for value in values
              if q1 - fence <= value <= q3 + fence]
    if not inside:
        return q1, q3
    return min(inside), max(inside)


def _summary_whiskers(summary):
    """The 1.5 IQR fence, cut to the stored minimum and maximum.

    A stored five-number summary keeps no single values, so the outermost
    observation inside the fence is not known; the fence itself is the closest
    stored bound, and the stored minimum and maximum still cap it.
    """
    q1, q3 = summary["q1"], summary["q3"]
    fence = (q3 - q1) * 1.5
    return max(summary["min"], q1 - fence), min(summary["max"], q3 + fence)


def _box_domain(rows):
    """The x range the Sage plot uses: the data and 0, padded by 8% a side."""
    values = [0.0]
    for row in rows:
        values.extend((row["low"], row["high"]))
        if row.get("expected") is not None:
            values.append(row["expected"])
    low, high = min(values), max(values)
    pad = (high - low) * 0.08 if high > low else 0.25
    return low - pad, high + pad


def _count_warning(count):
    """The extra class that marks a box built from fewer than three values."""
    return " warn" if isinstance(count, int) and count < 3 else ""


def _box_chart(rows, aria_label, axis_title=""):
    """One horizontal box per row: {label, n, low, q1, median, q3, high}.

    This is the Sage benchmark box plot, drawn the same way: seven grid lines
    over a range that holds 0 and is padded by 8% on each side, a coloured
    whisker with end caps, a tinted box for the middle half,
    a median bar that reaches a little past the box, a white diamond on the
    median, the count on the right, the label on the left, and a tinted band
    over the row under the pointer.
    """
    if not rows:
        return ""
    lo, hi = _box_domain(rows)
    span = hi - lo
    height = _BOX_LEAD + _BOX_ROW * len(rows) + _BOX_FOOT
    bottom = height - _BOX_FOOT
    decimals = 1 if span >= 1 else 2

    def x_at(value):
        return _BOX_PLOT_L + (value - lo) / span * _BOX_PLOT_W

    parts = [
        f'<svg class="plot" viewBox="0 0 {_BOX_W} {height}" '
        f'preserveAspectRatio="xMidYMid meet" role="img" '
        f'aria-label="{html.escape(aria_label, quote=True)}">'
    ]
    for step in range(7):
        tick = lo + span * step / 6
        x = x_at(tick)
        parts.append(f'<line class="box-grid" x1="{x:.1f}" y1="14" '
                     f'x2="{x:.1f}" y2="{bottom}"/>')
        parts.append(f'<text class="axis-x box-tick" x="{x:.1f}" '
                     f'y="{bottom + 23}" text-anchor="middle">'
                     f'{tick:.{decimals}f}</text>')
    # The expected value is 0 error: a faint dashed line marks it, so a reader
    # can see how far each box sits from no error.
    zero = x_at(0.0)
    parts.append(f'<line class="box-zero" x1="{zero:.1f}" y1="14" '
                 f'x2="{zero:.1f}" y2="{bottom}"/>')
    for index, row in enumerate(rows):
        low, q1, middle = row["low"], row["q1"], row["median"]
        q3, high = row["q3"], row["high"]
        colour = row.get("colour", OPENMS_PALETTE[0])
        centre = _BOX_LEAD + _BOX_ROW * index + 23
        label = row["label"]
        count = row.get("n", 0)
        full_low = row.get("full_min", low)
        full_high = row.get("full_max", high)
        summary = (f"{label}: median {middle:.3f}, middle half "
                   f"{q1:.3f}\u2013{q3:.3f}, whiskers {low:.3f}\u2013{high:.3f}, "
                   f"values {full_low:.3f}\u2013{full_high:.3f}")
        half = f"{q1:.3f} \u2013 {q3:.3f}"
        extent = f"{full_low:.3f} \u2013 {full_high:.3f}"
        marks = [
            f'<line class="box-whisker" x1="{x_at(low):.1f}" y1="{centre}" '
            f'x2="{x_at(high):.1f}" y2="{centre}" stroke="{colour}"/>',
            f'<line class="box-cap" x1="{x_at(low):.1f}" y1="{centre - 6}" '
            f'x2="{x_at(low):.1f}" y2="{centre + 6}" stroke="{colour}"/>',
            f'<line class="box-cap" x1="{x_at(high):.1f}" y1="{centre - 6}" '
            f'x2="{x_at(high):.1f}" y2="{centre + 6}" stroke="{colour}"/>',
            f'<rect class="box-body" x="{x_at(q1):.1f}" y="{centre - 10}" '
            f'width="{max(x_at(q3) - x_at(q1), 1):.1f}" height="{_BOX_BAR}" '
            f'fill="{colour}" stroke="{colour}"/>',
            # The median bar is 4 units taller than the box, so it stays
            # visible when the white diamond covers its middle.
            f'<line class="box-median" x1="{x_at(middle):.1f}" '
            f'y1="{centre - 12}" x2="{x_at(middle):.1f}" y2="{centre + 12}" '
            f'stroke="{colour}"/>',
            # The diamond sits on the median bar. It takes the text colour,
            # so it is black on the day theme and light on the night theme.
            f'<path class="box-median-mark" d="M {x_at(middle):.1f} '
            f'{centre - 6} l 6 6 l -6 6 l -6 -6 Z"/>',
        ]
        parts.append(
            f'<g class="box">{"".join(marks)}</g>'
            f'<text class="axis-y box-label" x="{_BOX_LABEL_X}" '
            f'y="{centre + 4}" text-anchor="end">{html.escape(label)}</text>'
            # A count under 3 is too small for a box: show it as a warning.
            f'<text class="axis-y box-count{_count_warning(count)}" '
            f'x="{_BOX_COUNT_X}" y="{centre + 4}">n={count:,}</text>'
            # The whole row is one target: hover or focus shows the numbers at
            # once, without the browser's one second title delay.
            f'<rect class="box-hit" x="0" y="{centre - 23}" '
            f'width="{_BOX_W}" height="{_BOX_ROW}" tabindex="0" role="img" '
            f'aria-label="{html.escape(summary, quote=True)}" '
            f'data-kind="box" data-group="{html.escape(label, quote=True)}" '
            f'data-n="{row.get("n", 0):,}" '
            f'data-median="{middle:.3f}" data-half="{half}" '
            f'data-range="{extent}"/>'
        )
    parts.append(
        f'<text class="box-axis-title" '
        f'x="{_BOX_PLOT_L + _BOX_PLOT_W / 2:.1f}" y="{bottom + 49}" '
        f'text-anchor="middle">{html.escape(axis_title)}</text>'
    )
    parts.append("</svg>")
    return "".join(parts)


def _box_legend(entries):
    """One colour swatch per row, then the median diamond and the zero line."""
    items = []
    for name, colour in entries:
        items.append(
            f'<span class="legend-item"><span class="legend-dot" '
            f'style="background:{colour}"></span>{html.escape(name)}</span>'
        )
    items.append('<span class="legend-item"><span class="legend-median">'
                 '\u25c6</span>Median</span>')
    items.append('<span class="legend-item"><span class="legend-zero">'
                 '</span>Expected 0</span>')
    return f'<div class="quant-legend">{"".join(items)}</div>'


def quant_box_plot(groups):
    """One box per software: the spread of its stored median |log2 error|.

    A stored submission keeps one median absolute log2 error per parcel, so
    each box here is the spread of those values over one software's
    submissions. Nothing is resampled and no value is estimated.
    """
    names = sorted(name for name, values in groups.items() if values)
    if not names:
        return ""
    rows = []
    colours = _row_colours(len(names))
    for index, name in enumerate(names):
        values = groups[name]
        low, q1, middle, q3, high = _quartiles(values)
        whisker_low, whisker_high = _tukey_whiskers(values, q1, q3)
        rows.append({"label": name, "n": len(values), "low": whisker_low,
                     "q1": q1, "median": middle, "q3": q3,
                     "high": whisker_high, "full_min": low, "full_max": high,
                     "colour": colours[index]})
    svg = _box_chart(rows, "Median absolute log2 error per stored "
                           "submission, by software",
                     axis_title="|log\u2082 error| (lower is closer to the "
                                "expected ratio)")
    values = sum(len(values) for values in groups.values())
    return (
        f'<figure class="chart box-figure" id="quant-box">'
        f'{_box_legend([(name, colours[index]) for index, name in enumerate(names)])}'
        f'{svg}</figure>'
        f'<p class="chart-note">Each row is one software of the stored '
        f'ProteoBench submissions ({len(names)} software, {values} values). '
        f'Boxes: middle 50%; the bar and diamond in the middle: median; '
        f'whiskers: the outermost value within 1.5 times the middle half; the '
        f'dashed line: the expected value of 0 error. A count under 3 is shown '
        f'in the warning colour. A submission stores one value per parcel, not '
        f'one per precursor, so this is the spread of those values.</p>'
    )


def _summary_is_drawable(summary):
    """True when a stored summary holds all five finite numbers."""
    if not isinstance(summary, dict):
        return False
    for key in ("min", "q1", "median", "q3", "max"):
        value = summary.get(key)
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or not math.isfinite(value)):
            return False
    return True


def _quant_result_label(data):
    """A short name for one result that carries a quantification summary."""
    run = data.get("run") or {}
    label = run.get("run_id") or data.get("run_id") or data.get("label") or "result"
    software = ((data.get("identity") or {}).get("software") or {}).get("name")
    return f"{label} \u00b7 {software}" if software else str(label)


def load_quant_summaries(results_dir):
    """Stored per-precursor |log2 error| summaries, one group per result.

    ``benchmark/report/report_generate.py proteobench --intermediate`` writes a
    ``quantification`` block into the result JSON: the five-number summary of
    the per-precursor absolute error, per species and once for all precursors.
    A page reads those numbers and computes nothing, the same way the Sage CI
    page reads its stored quantiles. A result without the block adds no box.
    """
    groups = {}
    if not results_dir or not os.path.isdir(results_dir):
        return groups
    for path in sorted(glob.glob(os.path.join(results_dir, "**", "*.json"),
                                 recursive=True)):
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        block = data.get("quantification")
        if not isinstance(block, dict):
            continue
        rows = []
        overall = block.get("global")
        if _summary_is_drawable(overall):
            rows.append(("all", overall))
        by_species = block.get("by_species")
        if isinstance(by_species, dict):
            for species, summary in sorted(by_species.items()):
                if _summary_is_drawable(summary):
                    rows.append((str(species), summary))
        if not rows:
            continue
        boxes = []
        colours = _row_colours(len(rows))
        for index, (name, summary) in enumerate(rows):
            count = summary.get("n")
            whisker_low, whisker_high = _summary_whiskers(summary)
            boxes.append({"label": name,
                          "n": count if isinstance(count, int) else 0,
                          "low": whisker_low,
                          "q1": summary["q1"], "median": summary["median"],
                          "q3": summary["q3"], "high": whisker_high,
                          "full_min": summary["min"],
                          "full_max": summary["max"],
                          "colour": colours[index]})
        groups.setdefault(_quant_result_label(data), []).extend(boxes)
    return groups


def quant_summary_box_plot(summaries):
    """One box per species for each stored per-precursor summary."""
    figures = []
    for label, rows in summaries.items():
        svg = _box_chart(
            rows, f"Absolute log2 error per precursor, {label}",
            axis_title="|log\u2082 error| per precursor (lower is closer to "
                       "the expected ratio)")
        legend = _box_legend([(row["label"], row["colour"]) for row in rows])
        figures.append(
            f'<figure class="chart box-figure">'
            f'<figcaption><span class="chart-title">{html.escape(label)}'
            f'</span></figcaption>{legend}{svg}</figure>')
    if not figures:
        return ""
    return "".join(figures) + (
        '<p class="chart-note">Lower is closer to the expected ratio. Each box '
        'is the spread of the absolute log2 error over every stored precursor '
        'at the headline cutoff, so the diamond equals the median |log2 error| '
        'of that result. Whiskers stop at 1.5 times the middle half, cut to the '
        'stored minimum and maximum. A count under 3 is shown in the warning '
        'colour.</p>')


def quantification_panel(openms_runs, tool_results, external=None,
                         summaries=None):
    """The Quantification view, built from the same metric definitions.

    This is not a separate quantification pipeline: the columns are whatever
    metrics the stored reference results hold, printed with their own label,
    unit and better-direction. An OpenMS run shows up here as soon as a run
    records the same metrics; nothing is estimated to fill the gap.
    """
    esc = html.escape
    columns = _table_columns(tool_results)
    notice = (
        '<div class="quant-block">'
        '<h3>Quantification metrics in the stored results</h3>'
        f'<p>Every value below is read from a stored result; a metric a result '
        f'does not record stays empty. {len(tool_results)} reference result(s) '
        f'and {len(openms_runs)} OpenMS run(s) are stored. A metric appears here '
        'once a benchmark script records it, and never before.</p></div>'
    )

    summary_html = ""
    if summaries:
        summary_html = (
            '<div class="quant-block">'
            '<h3>OpenMS quantification error per precursor</h3>'
            '<p class="dim">Read from the stored five-number summaries: one '
            'result per figure and one box per species.</p>'
            f'{quant_summary_box_plot(summaries)}</div>')

    box = quant_box_plot(external or {})
    box_html = (
        '<div class="quant-block">'
        '<h3>Quantification error by software (stored ProteoBench submissions)</h3>'
        '<p class="dim">Reference context: submissions stored under '
        '<code>benchmark/results/proteobench/external</code>. They are not '
        'OpenMS runs.</p>'
        f'{box}</div>'
    ) if box else ""

    if tool_results:
        header = "".join(
            f'<th class="num">{esc(metric_title(spec))}'
            f'<span class="cell-note">{esc(spec["better"])} is better</span></th>'
            for spec in columns)
        rows = ""
        for result in tool_results:
            tool = result.get("tool") or {}
            label = str(rg._run_id(result) or result.get("label") or "?")
            cells = "".join(_metric_td(result, spec) for spec in columns)
            rows += (
                f"<tr><td>{esc(label)}</td>"
                f'<td class="dim">{esc(str(tool.get("name", "")))} '
                f'{esc(str(tool.get("version", "")))}</td>'
                f'<td class="dim">{esc(str(rg._dataset(result)) or "not recorded")}</td>'
                f"{cells}</tr>"
            )
        table = (
            '<div class="quant-block">'
            '<h3>Reference results (not benchmark runs)</h3>'
            '<p class="dim">Stored results that carry metric values. They are '
            'context, not OpenMS runs.</p>'
            f'<div class="table-wrap"><table>'
            f'<thead><tr><th>Result</th><th>Tool</th><th>Dataset</th>{header}</tr></thead>'
            f'<tbody>{rows}</tbody></table></div></div>'
        )
    else:
        table = '<p class="dim">No stored result records a metric for this view.</p>'

    return f'<div class="quant">{notice}{summary_html}{box_html}{table}</div>'


# ---------------------------------------------------------------------------
# page
# ---------------------------------------------------------------------------

CSS = """
/* A day and night palette, with a switch in the header. The page starts on the
   system theme and remembers what the reader picked. */
:root{
  color-scheme:dark;
  --bg:#0a0a0a; --panel:#141414; --panel-2:#1d1d1d; --line:#2a2a2a;
  --ink:#ededed; --muted:#8f8f8f; --plot:#ededed; --accent:#ededed;
  --ok:#5fd39a; --ok-bg:rgba(95,211,154,.14); --bad:#f07178;
  --bad-bg:rgba(240,113,120,.14); --warn:#e3b341; --warn-bg:rgba(227,179,65,.14);
  --ref-fg:#b39dfb; --ref-bg:rgba(179,157,251,.14);
  --tip-bg:#1a1a1a; --tip-shadow:0 10px 24px rgba(0,0,0,.55);
  --mono:"SFMono-Regular",Consolas,"Liberation Mono",Menlo,monospace;
  --sans:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
}
:root[data-theme="light"]{
  color-scheme:light;
  --bg:#fafafa; --panel:#ffffff; --panel-2:#f2f3f5; --line:#e6e8eb;
  --ink:#15181c; --muted:#66707c; --plot:#1f2937; --accent:#1f2937;
  --ok:#0f7a52; --ok-bg:rgba(15,122,82,.10); --bad:#b3261e;
  --bad-bg:rgba(179,38,30,.08); --warn:#8a5a06; --warn-bg:rgba(180,120,0,.12);
  --ref-fg:#5b3fd6; --ref-bg:rgba(91,63,214,.10);
  --tip-bg:#ffffff; --tip-shadow:0 8px 22px rgba(16,24,40,.14);
}
@media (prefers-color-scheme: light){
  :root:not([data-theme]){
    color-scheme:light;
    --bg:#fafafa; --panel:#ffffff; --panel-2:#f2f3f5; --line:#e6e8eb;
    --ink:#15181c; --muted:#66707c; --plot:#1f2937; --accent:#1f2937;
    --ok:#0f7a52; --ok-bg:rgba(15,122,82,.10); --bad:#b3261e;
    --bad-bg:rgba(179,38,30,.08); --warn:#8a5a06; --warn-bg:rgba(180,120,0,.12);
    --ref-fg:#5b3fd6; --ref-bg:rgba(91,63,214,.10);
    --tip-bg:#ffffff; --tip-shadow:0 8px 22px rgba(16,24,40,.14);
  }
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:13px/1.5 var(--sans);
  -webkit-font-smoothing:antialiased}
.page{max-width:1120px;margin:0 auto;padding:36px 24px 64px}
body::before{content:"";position:fixed;top:0;left:0;right:0;height:3px;z-index:10;
  background:linear-gradient(90deg,#ffb401 0%,#ff7501 22%,#ff03cb 54%,#b503ff 77%,#3157e9 100%)}
h1{font-size:27px;font-weight:650;margin:0;letter-spacing:-.02em;line-height:1.15}
.brand{display:flex;align-items:center;gap:18px;margin-bottom:14px}
.brand-link{display:flex;align-items:center;border-bottom:0;flex:0 0 auto;
  border-radius:6px}
.brand-link:hover{border-bottom:0;opacity:.85}
.brand-link:focus-visible{outline:2px solid var(--ref-fg);outline-offset:3px}
.brand-logo svg{height:48px;width:auto;display:block}
.brand-logo-light{display:none}
:root[data-theme="light"] .brand-logo-dark{display:none}
:root[data-theme="light"] .brand-logo-light{display:block}
@media (prefers-color-scheme: light){
  :root:not([data-theme]) .brand-logo-dark{display:none}
  :root:not([data-theme]) .brand-logo-light{display:block}
}
.toggle{appearance:none;font:inherit;font-size:11.5px;color:var(--muted);
  background:transparent;border:0;padding:0;cursor:pointer;margin-left:auto;
  align-self:flex-start;margin-top:6px;display:flex;align-items:center;gap:8px}
.toggle:focus-visible{outline:2px solid var(--ref-fg);outline-offset:4px;
  border-radius:999px}
/* A sun and a moon icon instead of the words Day and Night, as the Sage page
   shows the theme. The icon of the mode in use is bright, the other is dim. */
.toggle-icon{display:inline-flex;color:var(--muted);
  transition:color .15s ease}
.toggle-icon svg{width:14px;height:14px;display:block}
.toggle:hover .toggle-icon{color:var(--ink)}
.toggle[aria-checked="false"] .toggle-day,
.toggle[aria-checked="true"] .toggle-night{color:var(--ink)}
/* No switch track: the two icons are the whole control, and a click swaps
   the bright one. */
.toggle{gap:10px}
.brand-sub{color:var(--muted);font-size:12px;margin:4px 0 0}
.brand-text{min-width:0}
.intro{max-width:64rem;margin:0 0 20px}
.intro p{margin:0 0 8px;font-size:13.5px;line-height:1.55;color:var(--ink)}
.intro p:last-child{margin-bottom:0}
.note-top{color:var(--muted);font-size:12px;margin:0;max-width:64rem}
.summary{color:var(--muted);font-size:12.5px;margin:0 0 18px}
.summary b{color:var(--ink);font-weight:600}
.summary .sep{margin:0 8px;opacity:.6}
nav.tabs{display:flex;gap:26px;width:max-content;margin:0 0 24px;
  border-bottom:1px solid var(--line)}
.tab{appearance:none;border:0;background:transparent;color:var(--muted);font:inherit;
  font-size:13px;font-weight:500;padding:8px 0 9px;border-radius:0;cursor:pointer}
.tab:hover{color:var(--ink)}
.tab.active{background:none;color:var(--ink);box-shadow:inset 0 -2px 0 0 #ff7501}
.panel{display:none}
.panel.active{display:block}
h2.section-title{font-size:13px;font-weight:600;color:var(--ink);margin:0 0 14px}
.section-note{color:var(--muted);font-size:12px;margin:0 0 18px;max-width:64rem}
.cards{display:grid;gap:16px;grid-template-columns:repeat(3,minmax(0,1fr))}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;
  padding:16px 18px 14px;display:flex;flex-direction:column}
.card-top{display:flex;flex-direction:column;gap:3px;min-width:0}
.card-id{font-size:17px;font-weight:600;white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis}
.card-desc{color:var(--muted);font-size:13px;line-height:1.4;min-width:0}
.card-commit{margin:9px 0 0}
.commit-chip{display:inline-block;font-family:var(--mono);font-size:11px;color:var(--muted);
  background:var(--panel-2);border-radius:5px;padding:2px 7px;white-space:nowrap}
.commit-chip a{color:var(--muted)}
.card-context{color:var(--muted);font-size:11.5px;margin:8px 0 16px}
.metrics{display:grid;grid-template-columns:1fr 1fr;gap:14px 18px}
.metric{display:flex;flex-direction:column;gap:3px;min-width:0}
/* The status pill is wider than its label: centre the label over the pill and
   keep the pair at the card's left edge. */
.metric-status{display:grid;justify-items:center;width:max-content}
.metric-label{font-size:10px;letter-spacing:.07em;text-transform:uppercase;color:var(--muted)}
.metric-value{font-size:17px;font-weight:600;font-variant-numeric:tabular-nums;
  line-height:1.2}
.chip{display:inline-flex;align-items:center;justify-content:center;
  padding:2px 9px;border-radius:999px;font-size:11px;line-height:1.35;
  text-align:center;font-weight:600;border:1px solid transparent;
  white-space:nowrap}
.chip.ok{background:var(--ok-bg);color:var(--ok)}
/* Capitals centre in the pill; a descender (the "p" of "pass") does not. */
.chip.verdict{text-transform:uppercase}
.chip.bad{background:var(--bad-bg);color:var(--bad)}
.chip.warn{background:var(--warn-bg);color:var(--warn)}
.chip.neutral{background:var(--panel-2);color:var(--muted);border-color:var(--line)}
.chip.reference{background:var(--ref-bg);color:var(--ref-fg)}
.chip.runtime-source,.chip.runtime-package,.chip.runtime-reference{background:none;
  border:0;padding:0;color:var(--muted);font-weight:400}
.card-run{color:var(--muted);font-size:11px;margin:auto 0 0;padding-top:14px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.card-run a{color:var(--muted)}
.missing{color:var(--muted);font-style:italic}
.dim{color:var(--muted)}
.mono{font-family:var(--mono)}
a{color:inherit;text-decoration:none;border-bottom:1px solid var(--line)}
a:hover{border-bottom-color:var(--muted)}
.dataset-series{margin-bottom:46px}
.series-head h3{margin:0;font-size:21px;font-weight:600;letter-spacing:-.01em}
.series-desc{color:var(--muted);font-size:13.5px;font-weight:400}
.series-meta{color:var(--muted);font-size:12.5px;margin:6px 0 18px}
.series-meta .sep{margin:0 7px;opacity:.6}
.chart-row{display:grid;gap:16px;grid-template-columns:repeat(3,minmax(0,1fr))}
.chart{margin:0;background:var(--panel);border:1px solid var(--line);
  border-radius:12px;padding:16px 18px 12px;display:flex;flex-direction:column}
figcaption{margin:0 0 10px}
.chart-title{font-size:13.5px;color:var(--muted)}
svg.plot{width:100%;height:auto;display:block;overflow:visible}
svg.plot .grid{stroke:var(--line);stroke-width:1}
svg.plot .axis-y,svg.plot .axis-x{fill:var(--muted);font-size:11px;font-family:var(--mono)}
svg.plot .series-line{fill:none;stroke:var(--plot);stroke-width:1.75;stroke-linejoin:round;
  stroke-linecap:round}
svg.plot .series-dot{fill:var(--plot);stroke:var(--bg);stroke-width:1.5}
/* The target of every run: wide enough to hit, invisible until hovered or
   focused, and always the element that carries the tooltip and the label. */
svg.plot .series-hit{fill:transparent;stroke:transparent;stroke-width:1;cursor:pointer}
svg.plot .series-hit:hover,svg.plot .series-hit:focus{fill:var(--plot);
  fill-opacity:.18;stroke:var(--plot);outline:none}
/* The summarised view: one dot for each group of runs. */
svg.plot .cluster-dot{fill:var(--plot);stroke:var(--bg);stroke-width:1.5}
svg.plot .cluster-hit{fill:transparent;stroke:transparent;cursor:pointer}
svg.plot .cluster-hit:hover,svg.plot .cluster-hit:focus{fill:var(--plot);
  fill-opacity:.18;stroke:var(--plot);outline:none}
svg.plot .summarised{display:none}
html[data-runs="summary"] svg.plot .every-run{display:none}
html[data-runs="summary"] svg.plot .summarised{display:inline}
.run-mode{display:inline-flex;margin:0 0 22px;border:1px solid var(--line);
  border-radius:9px;overflow:hidden}
.run-mode .run-btn{background:none;border:0;color:var(--muted);font:inherit;
  font-size:12px;padding:6px 12px;cursor:pointer}
.run-mode .run-btn:hover{color:var(--ink)}
.run-mode .run-btn.active{background:var(--plot);color:var(--bg)}
.chart-latest{margin:12px 0 0;font-size:13px;color:var(--muted)}
.chart-latest b{color:var(--ink);font-weight:600;font-size:15px}
.delta{margin-left:8px}
.delta.warn{color:var(--warn)}
.delta.good{color:var(--ok)}
.delta.flat{color:var(--muted)}
.chart-empty{flex:1;min-height:232px;display:flex;flex-direction:column;
  justify-content:center;gap:5px;font-size:13px;color:var(--muted)}
.chart-empty p{margin:0}
.chart-empty strong{color:var(--ink);font-weight:500;font-size:15px}
.series-note{color:var(--muted);font-size:12px;margin:12px 0 0}
.controls{display:flex;flex-wrap:wrap;gap:18px;align-items:center;margin:0 0 16px;
  font-size:12px;color:var(--muted)}
.controls select{font:inherit;font-size:12px;background:var(--panel);color:var(--ink);
  border:1px solid var(--line);border-radius:6px;padding:4px 8px}
.controls .count b{color:var(--ink)}
.table-wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:12.5px}
th:last-child,td.status-cell{text-align:center;width:1%;white-space:nowrap}
th,td{padding:9px 8px;text-align:left;border-bottom:1px solid var(--line);
  vertical-align:middle}
thead th{font-size:10px;letter-spacing:.07em;text-transform:uppercase;color:var(--muted);
  font-weight:500;white-space:normal;padding-top:0;vertical-align:bottom}
tbody tr:hover td{background:var(--panel-2)}
tbody tr:last-child td{border-bottom:0}
td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:normal}
/* Two fixed label lines per metric keep every runs-table header the same
   height; the slightly tighter tracking pays for the two-line labels. */
#runs-table thead th.num{letter-spacing:.02em;font-size:9.5px;line-height:1.45;
  text-align:center}
/* Every column is centred: both label lines and the value below them sit on
   the same centre line, so no header sits off its number. */
#runs-table th,#runs-table td{text-align:center}
.table-wrap table{table-layout:auto}
#runs-table .ds-desc{max-width:210px}
td.nowrap{white-space:nowrap}
.cell-note{display:block;font-size:10.5px;color:var(--muted)}
/* The Sage box plot: a thin coloured whisker with short end caps, a box
   tinted to a quarter for the middle half, a median line as tall as the box
   and a diamond at the expected value. */
.box-whisker{fill:none;stroke-width:1.5}
.box-cap{stroke-width:1.5}
.box-body{fill-opacity:.25;stroke-width:1.5}
/* The diamond follows the text colour: black on the day theme, light on the
   night theme, so it always stands out from the box behind it. */
.box-median{stroke-width:3}
.box-zero{stroke:var(--ink);stroke-width:1;opacity:.2;stroke-dasharray:4 4}
.box-median-mark{fill:var(--ink)}
.box-grid{stroke:var(--ink);stroke-width:1;opacity:.12}
/* One target per box row: invisible, but wide and full height. */
.box-hit{fill:transparent;cursor:pointer}
.box-hit:hover,.box-hit:focus{fill:var(--ink);fill-opacity:.06;outline:none}
/* Box text uses the page font, not the mono font of the line charts, and the
   sizes of the Sage page: 13 px labels, 11 px counts, 12 px ticks. */
svg.plot .box-tick,svg.plot .box-label,svg.plot .box-count,
svg.plot .box-axis-title{font-family:var(--sans)}
svg.plot .box-tick{font-size:12px;fill:var(--muted)}
svg.plot .box-count.warn{fill:var(--warn)}
svg.plot .box-label{font-size:13px;fill:var(--ink)}
svg.plot .box-count{font-size:11px;fill:var(--muted)}
.box-axis-title{fill:var(--ink);font-size:13px}
.quant-legend{display:flex;flex-wrap:wrap;gap:16px;margin:0 0 14px;
  font-size:12px;color:var(--muted)}
.legend-item{display:inline-flex;align-items:center;gap:7px}
.legend-dot{display:inline-block;width:11px;height:11px;border-radius:2px}
.legend-median{display:inline-block;color:var(--ink);font-size:10px;line-height:1}
.legend-zero{display:inline-block;height:14px;border-left:1px dashed var(--muted)}
#quant-box svg{width:100%;max-width:820px;height:auto;display:block}
/* As on the Sage page: a narrow screen scrolls the box plot sideways instead
   of shrinking its text into an unreadable size. */
.box-figure{overflow-x:auto}
.box-figure svg{min-width:640px}
/* The reference table has room: keep metric labels and their direction on
   one line each, so no header breaks into a ragged stack of words. */
.quant thead th{white-space:nowrap}
.quant .cell-note{white-space:nowrap}
.ds-id{display:block;color:var(--ink);font-size:13.5px}
.ds-desc{display:block;font-size:11.5px;color:var(--muted);margin-top:2px}
td a{border-bottom:0;color:var(--muted)}
td a:hover{color:var(--ink)}
.quant-block{background:var(--panel);border:1px solid var(--line);border-radius:12px;
  padding:18px 20px;margin-bottom:18px}
.quant-block h3{margin:0 0 6px;font-size:14px;font-weight:600}
.quant-block p{margin:0 0 14px;color:var(--muted);font-size:12.5px;max-width:64rem}
.quant-block table th{background:none}
/* The closing note and the footer are one block at the bottom of the page,
   with a small gap between the lines instead of a wide one. */
.disclaimer{color:var(--muted);font-size:11.5px;margin:16px 0 0;max-width:70rem}
footer{color:var(--muted);font-size:11px;padding:8px 0 0}
.empty{color:var(--muted);border:1px solid var(--line);border-radius:12px;padding:18px}
code{font-family:var(--mono);font-size:11.5px;background:var(--panel-2);
  border-radius:4px;padding:1px 5px}
#tooltip{position:fixed;z-index:50;pointer-events:none;background:var(--tip-bg);
  border:1px solid var(--line);border-radius:8px;padding:9px 11px;font-size:11.5px;
  box-shadow:var(--tip-shadow);min-width:220px;color:var(--ink);display:none}
#tooltip .tt-head{font-weight:600;margin-bottom:6px;font-size:12px}
#tooltip .tt-row{display:flex;justify-content:space-between;gap:14px;color:var(--muted);
  line-height:1.6}
#tooltip .tt-row b{color:var(--ink);font-weight:500;font-family:var(--mono);font-size:10.5px}
@media (max-width:1000px){
  .cards{grid-template-columns:repeat(2,minmax(0,1fr))}
  .chart-row{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media (max-width:700px){
  .page{padding:20px 14px 48px}
  .cards,.chart-row{grid-template-columns:1fr}
  h1{font-size:20px}
  .brand{gap:12px;align-items:flex-start;flex-wrap:wrap}
  .brand-logo svg{height:40px}
  .toggle{margin-top:0}
}
"""

SCRIPT = """
(function(){
  /* theme: stored choice, else the system preference */
  var root = document.documentElement;
  var themeToggle = document.getElementById("theme-toggle");
  function applyTheme(theme){
    root.setAttribute("data-theme", theme);
    if (!themeToggle) { return; }
    var night = theme === "dark";
    themeToggle.setAttribute("aria-checked", night ? "true" : "false");
    themeToggle.setAttribute("aria-label", night ? "Night mode" : "Day mode");
    themeToggle.setAttribute("title", "Day and night");
  }
  var stored = null;
  try { stored = window.localStorage.getItem("openms-dashboard-theme"); } catch (err) {}
  var prefersLight = window.matchMedia
    && window.matchMedia("(prefers-color-scheme: light)").matches;
  applyTheme(stored === "light" || stored === "dark"
    ? stored : (prefersLight ? "light" : "dark"));
  if (themeToggle) {
    themeToggle.addEventListener("click", function(){
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next);
      try { window.localStorage.setItem("openms-dashboard-theme", next); } catch (err) {}
    });
  }

  var tabs = Array.prototype.slice.call(document.querySelectorAll(".tab"));
  var panels = Array.prototype.slice.call(document.querySelectorAll(".panel"));
  function show(name, push){
    var found = false;
    tabs.forEach(function(tab){
      var on = tab.getAttribute("data-panel") === name;
      tab.classList.toggle("active", on);
      tab.setAttribute("aria-selected", on ? "true" : "false");
      if (on) { found = true; }
    });
    if (!found) { return; }
    panels.forEach(function(panel){
      panel.classList.toggle("active", panel.id === "panel-" + name);
    });
    if (push && window.history && window.history.replaceState) {
      window.history.replaceState(null, "", "#" + name);
    }
  }
  tabs.forEach(function(tab){
    tab.addEventListener("click", function(){ show(tab.getAttribute("data-panel"), true); });
  });
  var initial = (window.location.hash || "").replace("#", "");
  if (initial) { show(initial, false); }

  /* chart tooltip */
  var tip = document.getElementById("tooltip");
  function row(label, value){
    var line = document.createElement("div");
    line.className = "tt-row";
    var cellLabel = document.createElement("span");
    cellLabel.textContent = label;
    var cellValue = document.createElement("b");
    cellValue.textContent = value;
    line.appendChild(cellLabel);
    line.appendChild(cellValue);
    return line;
  }
  function fill(dot){
    var data = dot.dataset;
    tip.textContent = "";
    var head = document.createElement("div");
    head.className = "tt-head";
    head.textContent = data.dataset + " · " + data.metric;
    tip.appendChild(head);
    tip.appendChild(row("Value", data.value));
    tip.appendChild(row("Run date", data.when));
    tip.appendChild(row("Commit", data.sha));
    tip.appendChild(row("Run", data.run));
    var configuration = (!data.config || data.config === "{}")
      ? "default" : data.config;
    tip.appendChild(row("Configuration", configuration));
    tip.appendChild(row("Status", data.status));
  }
  function place(event, dot){
    var box = dot.getBoundingClientRect();
    var left = box.left + box.width / 2 + 14;
    var top = box.top - tip.offsetHeight - 10;
    if (top < 8) { top = box.bottom + 14; }
    if (left + tip.offsetWidth > window.innerWidth - 8) {
      left = window.innerWidth - tip.offsetWidth - 8;
    }
    tip.style.left = Math.max(8, left) + "px";
    tip.style.top = Math.max(8, top) + "px";
  }
  function fillBox(box){
    var data = box.dataset;
    tip.textContent = "";
    var head = document.createElement("div");
    head.className = "tt-head";
    head.textContent = data.group + " \u00b7 |log\u2082 error|";
    tip.appendChild(head);
    tip.appendChild(row("Median", data.median));
    tip.appendChild(row("Middle 50%", data.half));
    tip.appendChild(row("Range", data.range));
    tip.appendChild(row("Values", data.n));
  }
  function bindTooltip(target, fillTarget){
    function on(event){
      fillTarget(target);
      tip.style.display = "block";
      place(event, target);
    }
    target.addEventListener("mouseenter", on);
    target.addEventListener("focus", on);
    target.addEventListener("mouseleave", function(){ tip.style.display = "none"; });
    target.addEventListener("blur", function(){ tip.style.display = "none"; });
  }
  function fillCluster(dot){
    var data = dot.dataset;
    tip.textContent = "";
    var head = document.createElement("div");
    head.className = "tt-head";
    head.textContent = data.dataset + " \u00b7 " + data.metric;
    tip.appendChild(head);
    tip.appendChild(row("Middle value of " + data.count + " runs", data.value));
    tip.appendChild(row("Runs", data.span));
    tip.appendChild(row("Range in the group", data.range));
  }
  Array.prototype.slice.call(document.querySelectorAll(".series-hit")).forEach(function(dot){
    bindTooltip(dot, fill);
  });
  Array.prototype.slice.call(document.querySelectorAll(".cluster-hit")).forEach(function(dot){
    bindTooltip(dot, fillCluster);
  });

  /* history detail: every run, or one dot for each group of five runs */
  var runButtons = Array.prototype.slice.call(document.querySelectorAll(".run-btn"));
  function setRunMode(mode){
    document.documentElement.setAttribute("data-runs", mode);
    runButtons.forEach(function(button){
      var on = button.dataset.runs === mode;
      button.classList.toggle("active", on);
      button.setAttribute("aria-pressed", on ? "true" : "false");
    });
    try { window.localStorage.setItem("openms-dashboard-runs", mode); } catch (error) {}
  }
  runButtons.forEach(function(button){
    button.addEventListener("click", function(){ setRunMode(button.dataset.runs); });
  });
  var savedRunMode = null;
  try { savedRunMode = window.localStorage.getItem("openms-dashboard-runs"); } catch (error) {}
  setRunMode(savedRunMode === "all" || savedRunMode === "summary"
    ? savedRunMode
    : (document.documentElement.getAttribute("data-runs") || "all"));
  Array.prototype.slice.call(document.querySelectorAll(".box-hit")).forEach(function(box){
    bindTooltip(box, fillBox);
  });

  /* table filter + sort */
  var table = document.getElementById("runs-table");
  if (!table) { return; }
  var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));
  var dataset = document.getElementById("filter-dataset");
  var benchmark = document.getElementById("filter-benchmark");
  var counter = document.getElementById("visible-count");
  function apply(){
    var shown = 0;
    rows.forEach(function(row){
      var ok = (dataset.value === "all" || dataset.value === row.dataset.dataset)
        && (benchmark.value === "all" || benchmark.value === row.dataset.benchmark);
      row.style.display = ok ? "" : "none";
      if (ok) { shown += 1; }
    });
    if (counter) { counter.textContent = String(shown); }
  }
  dataset.addEventListener("change", apply);
  benchmark.addEventListener("change", apply);
  apply();

})();
"""

_DASH = '<span class="missing" title="not recorded">&mdash;</span>'


def _head_lines(label):
    """A metric label over two lines: its first word, then the rest.

    The runs table is too narrow for one-line metric labels. Two fixed lines
    keep every header the same height and keep the words that belong together
    on one line, so "Median |log2 error|" reads "Median" above "|log2 error|".
    """
    words = label.split()
    if len(words) < 2:
        return html.escape(label)
    lines = (words[0], " ".join(words[1:]))
    return "<br>".join(
        html.escape(line).replace(" ", "&nbsp;") for line in lines
    )


def _table_head(columns):
    """Table header cells, one per metric definition the rows record."""
    cells = "<th>When</th><th>Commit</th><th>Dataset</th>"
    for spec in columns:
        cells += (f'<th class="num">{_head_lines(metric_title(spec))}</th>')
    return cells + "<th>Status</th>"


def render(openms_runs, tool_results, generated=None, external=None,
           summaries=None):
    """Render the complete dashboard page.

    ``external`` is the stored ProteoBench submissions grouped by software
    (``load_external_quant``); the Quantification view draws one box per
    software from it and says nothing when it is missing. ``summaries`` is the
    stored per-precursor error spread (``load_quant_summaries``); it draws one
    figure per result and says nothing when it is missing.
    """
    generated = generated or _dt.datetime.now(_dt.timezone.utc)
    esc = html.escape
    series_list = build_series(openms_runs)

    latest_cards = "".join(_latest_card(series) for series in series_list)
    if not latest_cards:
        latest_cards = '<div class="empty">No benchmark runs were found in the results tree.</div>'

    history_blocks = "".join(_history_block(series) for series in series_list)
    if not history_blocks:
        history_blocks = ('<div class="empty">No run history yet: a trend needs '
                          'at least one stored run per dataset.</div>')

    datasets = sorted({str(rg._dataset(r)) for r in openms_runs}
                      | {str(rg._dataset(t)) for t in tool_results})
    benchmarks = sorted({str(rg._benchmark_name(r)) for r in openms_runs}
                        | {str(rg._benchmark_name(t)) for t in tool_results})
    dataset_options = "".join(
        f'<option value="{esc(d, quote=True)}">{esc(d)}</option>' for d in datasets)
    benchmark_options = "".join(
        f'<option value="{esc(b, quote=True)}">{esc(b)}</option>' for b in benchmarks)

    n_runs = len(openms_runs)
    n_rows = n_runs + len(tool_results)
    smoke_runs = sum(1 for r in openms_runs if is_smoke(r))
    dated_runs = sum(1 for r in openms_runs if parse_run_at(rg._run_at(r)))
    # A long history opens summarised, so the first view stays readable; a
    # short one opens with every run. The switch changes it either way.
    default_mode = "summary" if n_runs > 40 else "all"
    table_entries = _table_entries(openms_runs, tool_results)
    table_columns = _table_columns([entry for _kind, entry in table_entries])
    table_html = f"""
      <div class="controls">
        <label>Dataset
          <select id="filter-dataset" aria-label="Filter by dataset">
            <option value="all">All</option>{dataset_options}
          </select>
        </label>
        <label>Benchmark
          <select id="filter-benchmark" aria-label="Filter by benchmark">
            <option value="all">All</option>{benchmark_options}
          </select>
        </label>
        <span class="count"><b id="visible-count">{n_rows}</b> of {n_rows} rows</span>
      </div>
      <div class="table-wrap">
        <table id="runs-table">
          <thead><tr>{_table_head(table_columns)}</tr></thead>
          <tbody>{table_rows(table_entries, table_columns)}</tbody>
        </table>
      </div>
      <p class="section-note" style="margin-top:14px">Rows marked
      <span class="chip reference">reference</span> are ProteoBench scorer
      results, not OpenMS runs. A blank metric is not recorded, never 0.</p>"""

    unavailable_quant = quantification_panel(openms_runs, tool_results, external,
                                             summaries)

    return f"""<!DOCTYPE html>
<html lang="en" data-runs="{default_mode}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OpenMS benchmark dashboard</title>
<style>{CSS}</style></head>
<body><div class="page">
  <header class="brand">
    <a class="brand-link" href="{esc(OPENMS_SITE_URL, quote=True)}"
       aria-label="OpenMS website" title="OpenMS website">
      <span class="brand-logo brand-logo-dark" aria-hidden="true">{LOGO_DARK}</span>
      <span class="brand-logo brand-logo-light" aria-hidden="true">{LOGO_LIGHT}</span>
    </a>
    <div class="brand-text">
      <h1>Benchmark dashboard</h1>
      <p class="brand-sub">Nightly benchmark results for OpenMS/OpenMS-benchmarking</p>
    </div>
    <button class="toggle" id="theme-toggle" type="button" role="switch"
            aria-checked="false" aria-label="Night mode" title="Day and night">
      <span class="toggle-icon toggle-day" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
             stroke-width="1.7" stroke-linecap="round">
          <circle cx="12" cy="12" r="4"/>
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>
        </svg>
      </span>
      <span class="toggle-icon toggle-night" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
             stroke-width="1.7" stroke-linecap="round"
             stroke-linejoin="round">
          <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>
        </svg>
      </span>
    </button>
  </header>
  <div class="intro">
    <p>{esc(st.LEAD)}</p>
    <p class="note-top">{esc(st.NOTE)}</p>
  </div>
  <p class="summary">
    <b>{n_runs}</b> Runs<span class="sep">&middot;</span>
    <b>{len(series_list)}</b> Series<span class="sep">&middot;</span>
    <b>{len(datasets)}</b> Datasets<span class="sep">&middot;</span>
    <b>{dated_runs}</b> Dated<span class="sep">&middot;</span>
    <a href="{esc(st.REPO_URL, quote=True)}">{esc(st.REPO_NAME)}</a><span class="sep">&middot;</span>
    {esc(generated.strftime('%Y-%m-%d'))}
  </p>

  <nav class="tabs" role="tablist">
    <button class="tab active" data-panel="latest" role="tab" aria-selected="true">Latest</button>
    <button class="tab" data-panel="history" role="tab" aria-selected="false">History</button>
    <button class="tab" data-panel="table" role="tab" aria-selected="false">Table</button>
    <button class="tab" data-panel="quantification" role="tab" aria-selected="false">Quantification</button>
  </nav>

  <section class="panel active" id="panel-latest" role="tabpanel">
    <p class="section-note">Latest run per dataset series. {smoke_runs} run(s)
    are smoke-test fixtures on small input. Every value shown is stored in the
    run's result JSON; a measurement the run does not record is left out.</p>
    <div class="cards">{latest_cards}</div>
  </section>

  <section class="panel" id="panel-history" role="tabpanel">
    <p class="section-note">Identification result, runtime and peak RSS against
    the real run dates. Every run is reachable: hover a point, or press Tab to
    focus it, for its value, commit, run, configuration and status. A missing
    value is a gap.</p>
    <div class="run-mode" role="group" aria-label="History chart detail">
      <button type="button" class="run-btn" data-runs="all"
              aria-pressed="false">Every run</button>
      <button type="button" class="run-btn" data-runs="summary"
              aria-pressed="false">Summarised, 5 runs a dot</button>
    </div>
    {history_blocks}
  </section>

  <section class="panel" id="panel-table" role="tabpanel">
    {table_html}
  </section>

  <section class="panel" id="panel-quantification" role="tabpanel">
    <p class="section-note">Shown only where the stored results hold the
    measurements it needs. A result without them adds no chart.</p>
    {unavailable_quant}
  </section>

  <p class="disclaimer">Series stay separate by dataset, build source and
  configuration, so values from different series are never drawn as one trend.
  A missing measurement is shown as not recorded, never as 0.</p>

  <footer>Generated from the stored result JSONs by
  <code>benchmark/dashboard_generate.py</code>
  ({esc(generated.strftime('%Y-%m-%d %H:%M UTC'))}) &middot; schema
  {esc(rg.SCHEMA)} &middot; <a href="report.html">single-run report</a></footer>
</div>
<div id="tooltip" role="tooltip"></div>
<script>{SCRIPT}</script>
</body></html>
"""


def generate(results_dir, out_path, generated=None):
    """Load results_dir, render the dashboard to out_path. Returns stats."""
    openms_runs, tool_results = rg.load_results(results_dir)
    external = load_external_quant(os.path.join(results_dir, "proteobench",
                                                "external"))
    summaries = load_quant_summaries(results_dir)
    document = render(openms_runs, tool_results, generated=generated,
                      external=external, summaries=summaries)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(document)
    return {"runs": len(openms_runs), "reference": len(tool_results),
            "series": len(build_series(openms_runs))}


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Generate the static OpenMS benchmark dashboard.")
    parser.add_argument("--results-dir", default=os.path.join(_HERE, "results"),
                        help="results tree to read (JSON results only)")
    parser.add_argument("--out", default=os.path.join(_HERE, "reports", "dashboard.html"),
                        help="output HTML path")
    parser.add_argument("--generated", default="",
                        help="ISO-8601 timestamp recorded as generation time "
                             "(default: now, UTC)")
    args = parser.parse_args(argv)

    generated = None
    if args.generated:
        generated = parse_run_at(args.generated)
        if generated is None:
            sys.exit(f"--generated {args.generated!r} is not an ISO-8601 timestamp")

    if not os.path.isdir(args.results_dir):
        sys.exit(f"results directory not found: {args.results_dir}")
    stats = generate(args.results_dir, args.out, generated=generated)
    print(f"dashboard written to {args.out} ({stats['runs']} run(s), "
          f"{stats['reference']} reference result(s), {stats['series']} series)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
