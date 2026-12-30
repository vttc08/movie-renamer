import os
import requests
import datetime
import xml.etree.ElementTree as ET
import ffmpeg
import time
import dotenv
import filedate
import shutil
from colorama import Fore, Back, Style
import configparser
import argparse
import base64
from pathlib import Path

parser = argparse.ArgumentParser(description='Rename the movie directory and subtitle files.')
parser.add_argument('directory', nargs='?', default='default', help='Directory to rename or change date')
parser.add_argument('dest_slug', nargs='?', default='data', help='Destination slug for Radarr')
directory = parser.parse_args().directory
dest_slug = parser.parse_args().dest_slug

if directory == 'default':
    dir = input('Enter the directory to rename or change date: ')
else:
    dir = directory

try:
    # Accept base64 encoded directory for Bash script handling of edge cases
    dir = base64.b64decode(dir).decode('utf-8')
except Exception as e: # Normal strings will fail, so use original string
    dir = dir

basename = os.path.basename(dir)

dotenv.load_dotenv()
movie_1 = os.getenv('MOVIE_PATH')
movie_2 = os.getenv('MOVIE_PATH2')
movie_3 = os.getenv('MOVIE_PATH3')
if dir.split('/')[2] == "data":
    movie_dir = movie_1
elif dir.split('/')[2] == "data2":
    movie_dir = movie_2
elif dir.split('/')[2] == "data3":
    movie_dir = movie_3
# movie_dir = os.getenv('MOVIE_PATH')

# loading configuration file
config_path = Path(__file__).resolve().parent / 'conf.ini'
config = configparser.ConfigParser()
with config_path.open(encoding='utf-8') as config_file:
    config.read_file(config_file)

if 'Movie Naming' not in config:
    raise ValueError(f'Missing [Movie Naming] section in {config_path}')

movie_conf = config['Movie Naming']

small_name = movie_conf['small_name']
UHD_name = movie_conf['UHD_name']
HD_name = movie_conf['HD_name']
sub_list = movie_conf['sub_list'].split(',')
renamed_subs = movie_conf['renamed_subs'].split(',')

def nfo_date():
    for file in os.listdir(dir):
        if file.endswith('.nfo'):
            with open(file, 'r', encoding='utf-8') as nfo:
                nfo_content = nfo.read()
                nfo_date = ET.fromstring(nfo_content).find('dateadded').text
                date = datetime.datetime.strptime(nfo_date, '%Y-%m-%d %H:%M:%S')
                dateadded = time.mktime(date.timetuple())
                
                nfo.close()
            return date

def size_detection():
    filesizes = []
    for file in os.listdir(dir):
        if file.endswith('.mkv'):
            size = os.stat(file).st_size
            filesizes.append((size, file))
            large_mkv_filesize = max(filesizes, key=lambda x: x[0])[0]
            large_mkv_file = [f[1] for f in filesizes if f[0] == large_mkv_filesize][0]
            small_mkv_filesize = min(filesizes, key=lambda x: x[0])[0]
            small_mkv_file = [f[1] for f in filesizes if f[0] == small_mkv_filesize][0]
    return large_mkv_file, small_mkv_file

def prober(large_mkv, small_mkv):
    large_mkv_file = ffmpeg.probe(large_mkv)
    resolution = int(large_mkv_file['streams'][0]['width'])
    os.rename(small_mkv, f'{basename} - {small_name}.mkv')
    if resolution > 1920:
        UHD(large_mkv)
    else:
        HD(large_mkv)

def UHD(file):
    new_name = f'{basename} - {UHD_name}.mkv'
    os.rename(file, new_name)

def HD(file):
    new_name = f'{basename} - {HD_name}.mkv'
    os.rename(file, new_name)

def sub(format):
    large_mkv, small_mkv = size_detection()
    name, ext = os.path.splitext(large_mkv)
    for item, language in zip (sub_list, renamed_subs):
        if format == 1:
            sub_format = f'{name}{language}.srt'
        if format == 2:
            sub_format = f'{name}{language}.srt'
            date = nfo_date()
            change_time(large_mkv, date)
            change_time(small_mkv, date)
        if os.path.exists(item):
            os.rename(item, sub_format)
    
def change_time(file, date):
    a_file = filedate.File(file)
    a_file.set(
        created = date,
        modified = date,
        accessed = date
    )

def refresh():
    dotenv.load_dotenv()
    url = f'{os.getenv("JF_URL")}/Library/Refresh?api_key={os.getenv("JF_API")}'
    headers = {'accept': '*/*'}
    response = requests.post(url, headers=headers)
    print(response.status_code)  

def ismoved(infile, outfile, start_time):
    try:
        filesize = os.path.getsize(infile)
    except FileNotFoundError:
        return False

    while True:
        if os.path.isfile(outfile):
            size = os.path.getsize(outfile) / (1024*1024*1024)
            current_time = time.time()
            elapsed_time = current_time - start_time
            return size, elapsed_time
        else:
            time.sleep(0.1)

def move(dir):
    # if the basename dir is not in the format "Text (Year)" then return error
    if not basename.endswith(")"):
        print("Folder name is not in the correct format")
        return

    # create a folder in the movie_dir with the same folder name as in dir
    if os.path.exists(movie_dir + basename):
        print("Folder already exists")
    else:
        os.mkdir(movie_dir + basename)
        print("Folder created")
        
        # Print the list of files in the directory for debugging
        print("Files in directory:", os.listdir(dir))
        
        # Loop through files in the directory
        for file in os.listdir(dir):
            print("Moving file:", file)
            shutil.move(file, movie_dir + basename)

        # change to this program dir and remove the original dir
        os.chdir("..")
        os.rmdir(dir)

def newfunction():
    print("new function has been added")
