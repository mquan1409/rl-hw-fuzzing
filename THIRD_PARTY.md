# Attribution

The repository's [MIT license](LICENSE) covers the project authors' original contributions. Retained third-party sources carry their respective licenses and notices.

- The local TheHuzz classroom implementation derives from the SETH lab code. Its BSD 3-Clause notice is retained in the [legacy directory](cva6-matched-chipyard17/legacy/LICENSE). The local feedback behavior is described in [Methods](METHODS.md).
- The MABFuzz policy file is from the [HWFuzzing repository](https://github.com/seth-lab-tamu/HWFuzzing), inspected at commit `8c4578f013a148a651e8a75e4a7280cf848c7fbc`. The upstream [Mozilla Public License 2.0](hwfuzzing-mab/LICENSE) accompanies that file.
- The RISC-V test harness carries [software](cva6-matched-chipyard17/legacy/software/riscv/LICENSE) and [environment](cva6-matched-chipyard17/legacy/software/riscv/env/LICENSE) notices. The SiFive binary-to-hex utility has an Apache-2.0 SPDX header. Preserve upstream notices when redistributing.
- Chipyard, the RISC-V toolchain, and Synopsys VCS are external installation prerequisites for live simulation. VCS requires a site-provided installation and license.
