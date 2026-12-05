set terminal pdfcairo enhanced color size 10in,6.6in font "DejaVu Sans,10"
set output 'figures/matched-growth.pdf'
set datafile separator ','
set multiplot layout 2,2 rowsfirst margins 0.085,0.98,0.10,0.91 spacing 0.085,0.16
set style line 1 lc rgb '#444444' lw 2
set style line 2 lc rgb '#2076ae' lw 2
set style line 3 lc rgb '#b75011' lw 2
set style line 4 lc rgb '#00856d' lw 2
set style line 5 lc rgb '#92549b' lw 2
policies='thehuzz ucb epsilon-greedy exp3 dqn'
labels='TheHuzz UCB Epsilon-greedy EXP3 DQN'
set key top left horizontal samplen 1 font ',8' maxcols 3
set grid ytics lc rgb '#dddddd'
set ylabel 'Median total RTL coverage (%)'
do for [panel=1:4] {
 study=(panel%2==1?'seed':'joint')
 metric=(panel<=2?4:5)
 set title (study eq 'seed'?'Seed selection (5 policies)':'Joint arms (4 policies)')
 if (panel==3) {set ylabel 'Median branch points covered'}
 if (panel>2) {set xlabel 'Programs executed (including starting seeds)'}
 if (panel==2 || panel==4) {unset ylabel}
 set xrange [0:(study eq 'seed'?2359:406)]
 plot for [i=(study eq 'seed'?1:2):5] 'tables/curves.csv' using (strcol(1) eq study && strcol(2) eq word(policies,i)?column(3):1/0):(column(metric)) with lines ls i title word(labels,i)
}
unset multiplot
