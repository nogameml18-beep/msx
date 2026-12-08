/**
 * Pinned Mediabunny 1.66.5 laboratory experiment. The default MPEG-TS search
 * chunk is 5 MiB. Smaller chunks may reduce sequential refinement reads.
 * Private internals are deliberately isolated here, never a release dependency.
 */
export function configureTsSeekChunk(track,bytes){
    if(![262144,524288,1048576,2097152].includes(bytes))throw Error('Unsupported TS search chunk');
    const stream=track?._backing?.elementaryStream,demuxer=stream?.demuxer;
    if(!demuxer||demuxer.seekChunkSize!==5*1024*1024||![188,192,204].includes(demuxer.packetStride))
        throw Error('Pinned TS demuxer layout changed');
    demuxer.seekChunkSize=bytes;
}
