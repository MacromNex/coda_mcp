# CODA MCP Integration Test Prompts

## Tool Discovery Tests

### Prompt 1: List All Tools
"What MCP tools are available from the coda server? Give me a brief description of each."

### Prompt 2: CODA-Specific Information
"Tell me about the coda tools. What can they do?"

### Prompt 3: Tool Details
"Explain how to use the predict_dna_activity tool, including all parameters."

## Sync Tool Tests

### Prompt 4: Basic DNA Activity Prediction
"Use predict_dna_activity to analyze this sequence: CTGTCTGAACAATGTTAGTTTTCAAACATCCAAGATTCCCTCCTCTGTGGCCAGGCATCTAGTGTCAGCTAGCACTCTCTTTTGTATCAATCCTCTATTGGATAGGGGCAGAGCTAGGCTATTTACCTTTCCCCCTGGAGAGGTGGGTACCTTATCTATTGATTCTGGGTATTGGGGGTGGGATATATGGATCTAAAGAA"

### Prompt 5: DNA Prediction with File Input
"Use predict_dna_activity with input_file='examples/data/inference/sample_sequences.txt' and save the output"

### Prompt 6: DNA Sequence Generation
"Generate 5 DNA sequences of length 100 using the MockGeneration algorithm"

### Prompt 7: DNA Sequence Validation
"Validate these DNA sequences: ['ATCGATCG', 'GGCCTTAA', 'INVALID123']"

### Prompt 8: Get CODA Information
"Get information about CODA capabilities using get_coda_info"

### Prompt 9: Error Handling - Invalid File
"Try running predict_dna_activity with input_file='/fake/nonexistent.txt'"

### Prompt 10: Error Handling - Invalid Sequence
"Try validating this invalid sequence: 'ATCG123XYZ'"

## Submit API Tests

### Prompt 11: Submit Long DNA Prediction
"Submit a DNA activity prediction job for the file 'examples/data/inference/sample_sequences.txt' using submit_dna_activity_prediction"

### Prompt 12: Check Job Status
"What's the status of job <job_id>?" (Replace with actual job ID from previous step)

### Prompt 13: Get Job Results
"Show me the results of job <job_id>"

### Prompt 14: View Job Logs
"Show the last 30 lines of logs for job <job_id>"

### Prompt 15: List All Jobs
"List all jobs with their current status"

### Prompt 16: Submit DNA Generation Job
"Submit a DNA sequence generation job with algorithm='FastSeqProp', length=200, n_proposals=50"

### Prompt 17: Submit Model Training Job
"Submit a CODA model training job using 'examples/data/training/dummy_train.tsv' as data file"

### Prompt 18: Cancel a Job
"Cancel job <job_id>" (Use a running job ID)

## Batch Processing Tests

### Prompt 19: Batch DNA Prediction
"Process multiple files in batch using submit_batch_dna_prediction with files: ['examples/data/inference/sample_sequences.txt', 'examples/data/samples/quick_test_sequences.fasta']"

### Prompt 20: Batch Results
"Get all results from batch job <batch_job_id>"

## End-to-End Scenarios

### Prompt 21: Full DNA Analysis Workflow
"I want to analyze DNA sequences. First, validate the sequences in examples/data/inference/sample_sequences.txt, then predict their activity, and finally generate 3 optimized sequences targeting K562 cells (target_feature=0)"

### Prompt 22: Model Training to Prediction Pipeline
"Train a CODA model using examples/data/training/dummy_train.tsv, then use the trained model to predict activity for sequences in examples/data/inference/sample_sequences.txt"

### Prompt 23: Sequence Design and Evaluation
"Generate 10 DNA sequences of length 150 targeting HepG2 cells, then validate all generated sequences and predict their activity"

### Prompt 24: Error Recovery Scenario
"Submit a DNA prediction job with an invalid file path. When it fails, show me the error log and then try again with the correct file path examples/data/inference/sample_sequences.txt"

### Prompt 25: Conditional Processing
"Check if examples/data/inference/sample_sequences.txt has more than 10 sequences. If yes, submit it for batch processing. Otherwise, analyze it directly with the sync tool."

## Performance and Monitoring Tests

### Prompt 26: Job Queue Management
"Submit 3 different jobs (prediction, generation, training) and then list all jobs to see their status"

### Prompt 27: Log Monitoring
"Submit a job and then monitor its progress by checking logs every few seconds until completion"

### Prompt 28: Multiple Job Types
"Submit both a quick DNA prediction and a long training job simultaneously, then track both"

## Parameter Testing

### Prompt 29: Custom Parameters - Prediction
"Use predict_dna_activity with custom parameters: batch_size=64, use_reverse_complement=False"

### Prompt 30: Custom Parameters - Generation
"Generate DNA sequences with these parameters: algorithm='SimulatedAnnealing', length=300, n_proposals=20, target_feature=2, energy_threshold=-0.7"

### Prompt 31: Custom Parameters - Training
"Submit training with custom parameters: max_epochs=3, batch_size=32, lr=0.0001"

### Prompt 32: Output File Specification
"Predict DNA activity and save results to 'my_predictions.csv'"

## Edge Cases and Error Scenarios

### Prompt 33: Empty Input
"Try to predict activity for an empty sequence list: []"

### Prompt 34: Very Long Sequence
"Test with a very long DNA sequence (repeat ATCG 1000 times)"

### Prompt 35: Special Characters
"Test sequence validation with special characters and edge cases"

### Prompt 36: Invalid Algorithm
"Try generating sequences with algorithm='NonExistentAlgorithm'"

### Prompt 37: Invalid Target Feature
"Try generation with target_feature=99 (invalid cell type)"

### Prompt 38: File Permission Issues
"Try to save output to a path that doesn't exist: /invalid/path/output.csv"

---

## Testing Notes

- Replace `<job_id>` and `<batch_job_id>` with actual IDs from previous commands
- Some prompts may take longer than others (submit API vs sync tools)
- Error prompts should return structured error messages, not crash
- All file paths are relative to the MCP server working directory
- Monitor job status for long-running operations