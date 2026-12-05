"""
- TODOs: 
    - optimize vdb_to_dict function
"""

import subprocess, os, re, json
import xml.etree.ElementTree as et, gzip
from tqdm import tqdm

import thehuzz_utils

# get the instance list of the core form the coverage file
def get_inst_list(xml_dir):
    inst_list = []

    for xml_file in os.listdir(xml_dir):
        with gzip.open(xml_dir + xml_file, 'rb')  as fin:
            tree = et.parse(fin)
            root = tree.getroot()
            for child in root:
                if child.tag == "instance_data":
                    if child.attrib["name"] not in inst_list:
                        inst_list.append(child.attrib["name"])

    fp = open("list.py", "w")
    fp.write("l = [ \n")
    fp.write('    "' + inst_list[0] + '"\n')
    for inst in inst_list[1:]:
        fp.write('    ,"' + inst + '"\n')
    fp.close()



# parses the xml files from a single vdb file
# currently extracts only detailed cov
# detailed cov output is a string of 0's ad 1's 
def vdb_xml_to_array(xml_file: str, instance_list, type = 'total'):
    with gzip.open(xml_file, 'rb')  as fin:
        tree = et.parse(fin)
    root = tree.getroot()
    detailed_cov = {key: '' for key in instance_list}

    # get cov data of all modules
    for child in root:
        if child.tag == "instance_data":
            if child.attrib["name"] in instance_list: 
                        # make sure that this instance is one of the instances
                        # we are interested in 
                detailed_cov[child.attrib["name"]] = child.attrib["value"]

    # append to single array and return
    detailed_cov_str = ''
    index = 0
    for mod, cov in detailed_cov.items():
        #make sure the order is correct: 
        if not (mod == instance_list[index]):
            print("ERROR: module list not matching when parsing xml")
            print(xml_file)
            print(index, mod, instance_list[index])
            exit()
        detailed_cov_str = ''.join([detailed_cov_str, cov])
        index += 1

    return detailed_cov_str

# take vdb, return dict of all cov points
def vdb_to_dict(vdb_dir: str, cov_types, vdb_cov_files, instance_list\
        , vdb_test_dir, type = 'total', error_string=''):

    bins = {} #coverage of the binary
    for (cov_type, vdb_cov_file) in zip(cov_types, vdb_cov_files):
        vdb_cov_file_full_path = os.path.join(vdb_dir, vdb_test_dir, vdb_cov_file)
        assert os.path.exists(vdb_cov_file_full_path), f"couldnt find the coverage file {vdb_cov_file_full_path} {error_string}"
        bins[cov_type] = vdb_xml_to_array(vdb_cov_file_full_path, instance_list, type)
    return bins


"""
- Note: This is NOT parallallized yet
"""
def parallel_merge_cov_points(merged_cov_dict, cov_data_dict, cov_increment_dict, debug_print=False):

    # note the tot cov so far
    tot_cov = {key: cov_str.count('1') for key, cov_str in merged_cov_dict.items()}

    for cov_type, cov_str in merged_cov_dict.items(): # cov_str is a string of 0's and 1's 
        new_merged_cov_arr = [*cov_str]
        itr = tqdm(cov_str, desc=f"------Merging {cov_type}") if debug_print else cov_str
        for i, cov_point in enumerate(itr): 
            # if cov point is already 1, no need to update merged cov and no incr in cov
            if not int(cov_point):
                prog_increasing_cov = -1
                for prog_no, cov_dict in cov_data_dict.items(): 
                    if cov_dict[cov_type][i] == '1':
                        prog_increasing_cov = prog_no
                        break
                new_merged_cov_arr[i] = str(int(prog_increasing_cov != -1)) # if we found a 1, then merged coverage is 1

                if prog_increasing_cov != -1: 
                    cov_increment_dict[prog_increasing_cov]['incr'][cov_type] += 1

        merged_cov_dict[cov_type] = ''.join(new_merged_cov_arr)


    # calculate the tot cov by adding the cov increments for each program: 
    itr = tqdm(cov_increment_dict.keys(), desc="------Computing total cov") if debug_print else cov_increment_dict.keys()
    for prog_name in itr:
        tot_cov = {cov_type: tot_cov[cov_type]+cov_increment_dict[prog_name]['incr'][cov_type] for cov_type in tot_cov.keys()}  
        cov_increment_dict[prog_name]['tot'] = {cov_type: tot_cov[cov_type] for cov_type in tot_cov.keys()}  

    return merged_cov_dict, cov_increment_dict


"""
Takes array of cov dicts and merges them
"""
def merge_cov_dicts(time, cov_data_dict, initial_cov=None, debug_print=False): 

    # start with the initial cov if present
    if initial_cov: 
        merged_cov_dict = initial_cov
    else: 
        example_cov_dict = cov_data_dict[next(iter(cov_data_dict))] # getting first key and then its value --> used as template dict
        merged_cov_dict = {key: '0'*len(data) for (key, data) in example_cov_dict.items()}
    cov_increment_dict = { prog_name: { 'id': prog_name\
                           , 'time': time\
                           , 'incr': {key: 0 for key in merged_cov_dict.keys()}\
                           , 'tot': {key: 0 for key in merged_cov_dict.keys()}} for prog_name in cov_data_dict.keys() }
    
    my_time = thehuzz_utils.Mytime() 

    # merge coverage and record the increment in coverage
    merged_cov_dict, cov_increment_dict = parallel_merge_cov_points(merged_cov_dict, cov_data_dict\
                            , cov_increment_dict, debug_print)
            
    return merged_cov_dict, cov_increment_dict


if __name__ == '__main__':
    temp = 1


####################
# depreciated code #
####################


