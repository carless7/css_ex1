# Question 1 simulation script (keeps original cw1.tcl untouched)
# Topology:
#   n0 -- n2 -- n3
#   n1 --/

set tracefile "q1_rfc793.tr"
set cwrtofile "q1_rfc793_cw_rto.log"

set ns [new Simulator]

set nf [open $tracefile w]
$ns trace-all $nf
set cwrto [open $cwrtofile w]

proc finish {} {
    global ns nf cwrto
    $ns flush-trace
    close $nf
    close $cwrto
    exit 0
}

proc tcp_get_first_available {tcp candidates default_value} {
    foreach varname $candidates {
        if {![catch {$tcp set $varname} value]} {
            return $value
        }
    }
    return $default_value
}

proc record_cw_rto {} {
    global ns tcp1 cwrto
    set now [$ns now]
    set cw [$tcp1 set cwnd_]

    # Try multiple names because RFC793edu builds expose different internals.
    set srtt_ticks [tcp_get_first_available $tcp1 {t_srtt_ srtt_} -1]
    set rttvar_ticks [tcp_get_first_available $tcp1 {t_rttvar_ rttvar_} -1]
    set rto_ticks [tcp_get_first_available $tcp1 {t_rtxcur_ rtxcur_ rto_ t_rto_ timeout_} -1]

    # Jacobson/Karels fallback in ticks when direct rto variable is unavailable/zero.
    set jk_rto_ticks -1
    if {$srtt_ticks >= 0 && $rttvar_ticks >= 0} {
        set jk_rto_ticks [expr {1.0*$srtt_ticks + 4.0*$rttvar_ticks}]
    }

    # Log columns: time cwnd srtt_ticks rttvar_ticks rto_ticks jk_rto_ticks
    puts $cwrto "$now $cw $srtt_ticks $rttvar_ticks $rto_ticks $jk_rto_ticks"
    $ns at [expr {$now + 0.01}] "record_cw_rto"
}

# Nodes
set n0 [$ns node]
set n1 [$ns node]
set n2 [$ns node]
set n3 [$ns node]

# Links required by statement
$ns duplex-link $n0 $n2 250Kb 20ms DropTail
$ns duplex-link $n1 $n2 250Kb 20ms DropTail
$ns duplex-link $n2 $n3 50Kb 500ms DropTail

# queue/buffer size at n2 bottleneck direction
$ns queue-limit $n2 $n3 20
$ns queue-limit $n3 $n2 20

# UDP + Exponential (n0->n3)
set udp0 [new Agent/UDP]
$ns attach-agent $n0 $udp0
set null0 [new Agent/Null]
$ns attach-agent $n3 $null0
$ns connect $udp0 $null0

set exp0 [new Application/Traffic/Exponential]
$exp0 set rate_ 50Kb
$exp0 set burst_time_ 500ms
$exp0 set idle_time_ 500ms
$exp0 set packetSize_ 1000
$exp0 attach-agent $udp0

# TCP RFC793 + CBR app (n1->n3)
set tcp1 [new Agent/TCP/RFC793edu]
$tcp1 set packetSize_ 1000
$tcp1 set window_ 10
$tcp1 set tcpTick_ 0.01
$tcp1 set add793slowstart_ true
$tcp1 set add793karnrtt_ true
$tcp1 set add793expbackoff_ true

$ns attach-agent $n1 $tcp1
set sink1 [new Agent/TCPSink]
$ns attach-agent $n3 $sink1
$ns connect $tcp1 $sink1

set cbr1 [new Application/Traffic/CBR]
$cbr1 set rate_ 50Kb
$cbr1 set packetSize_ 1000
$cbr1 attach-agent $tcp1

# Schedule
$ns at 0.0 "$cbr1 start"
$ns at 0.0 "record_cw_rto"
$ns at 20.0 "$exp0 start"
$ns at 180.0 "$exp0 stop"
$ns at 200.0 "finish"

$ns run