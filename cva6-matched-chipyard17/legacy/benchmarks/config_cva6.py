"""
This is the config script for cva6 related settings
"""
import os
from string import Template


#############
# VARIABLES #
#############

#paths (update these when you are setting up fuzzer or soc in a new place)
pt = {} # dictionary to store all paths

pt["sim_dir_t"] = Template(f"{os.path.join(os.environ['TMP_THEHUZZ_ROOT'], 'sim/sim_chipyard/')}/vcs_${{tno}}")  # dir where simulation is run
pt["core_dram_path"] = os.path.join(os.environ['THEHUZZ_ROOT'], 'benchmarks/cva6/dramsim2_ini') # copied from chipyard/generators/testchipip/src/main/resources

# other variables
core_name       = "cva6"
ready           = True # tells the fuzzer if this core is ready to be fuzzed
core_full_name  = "CVA6"
isa = "riscv"


################################
# EDIT WITH CAUTION BELOW THIS #
################################
#inferred paths (update these if the soc or fuzzer git repo structure is changed)

# general
pt["input_format"]     = 'mem'
pt["sim_out_path_t"]   = Template(f"{pt['sim_dir_t'].template}/sim.log") # vcs output file path
pt["trace_out_path_t"] = Template(f"{pt['sim_dir_t'].template}/trace_hart_0.log") # rtl trace output file path
pt["bug_out_path_t"]   = Template(f"{pt['sim_dir_t'].template}/bug.log") 
pt["cov_out_path_t"]   = Template(f"{pt['sim_dir_t'].template}/simv-chipyard-{core_full_name}Config.vdb") # rtl coverage o/p file path

pt["vdb_test_dir"] = "snps/coverage/db/testdata/test/"
pt["vdb_ext_test_dir"] = "snps/coverage/db/testdata/test_ext/"

top_instance = "TestDriver.testHarness.chiptop.system.tile_prci_domain.tile_reset_domain.cva6_tile.core.i_ariane"
max_sim_cycles = 340  # this is enough to run about 500 instructions 
time_fr_1_cycle = 10_000  # 10,000 ps = 10 ns = 100Mhz
tot_sim_time = max_sim_cycles * time_fr_1_cycle

