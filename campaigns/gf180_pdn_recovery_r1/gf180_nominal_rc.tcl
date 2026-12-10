# The pinned GF180 TC stack names 4.5-ohm single-cut vias in its technology LEF.
# PDNSim also needs that number on the cut layers to resolve generated via arrays.
foreach {key expected} {PLATFORM gf180 METAL_OPTION 5LM_1TM KVALUE 9 TRACK_OPTION 9t CORNER TC} {
    if {![info exists ::env($key)] || $::env($key) ne $expected} {
        error "GF180 via override requires $key=$expected"
    }
}
source $::env(PLATFORM_DIR)/setRC.tcl
set tech [ord::get_db_tech]
foreach layer {Via1 Via2 Via3 Via4} {
    set cut [$tech findLayer $layer]
    if {$cut eq "NULL" || [$cut getType] ne "CUT"} {
        error "Missing GF180 cut layer $layer"
    }
    set original [$cut getResistance]
    if {$original != 0.0 && $original != 4.5} {
        error "Unexpected nominal resistance for $layer: $original"
    }
    set_layer_rc -via $layer -resistance 4.5
    if {[$cut getResistance] != 4.5} {
        error "Via layer $layer did not receive 4.5 ohms"
    }
    puts "GF180_CUT_RESISTANCE_OHM $layer $original [$cut getResistance]"
}
