document.addEventListener('DOMContentLoaded', () => {
    // --- Element References ---
    const imageContainer = document.getElementById('image-container');
    const resetBtn = document.getElementById('reset-btn');
    const submitBtn = document.getElementById('submit-btn');
    const cancelBtn = document.getElementById('cancel-btn');
    const jsonOutput = document.getElementById('json-output');
    const loader = document.getElementById('loader');
    const resultsContainer = document.getElementById('results-container');
    const ocrOutput = document.getElementById('ocr-output');
    const audioPlayerContainer = document.getElementById('audio-player-container');

    // --- State Variables ---
    let annotations = {};
    let labelSequences = {};

    // --- CORRECTED INITIALIZATION ---
    let currentSessionId = document.getElementById('session-id-input').value;
    let upload_ocr_file = document.getElementById("upload_file").value;
    let filesArray = JSON.parse(upload_ocr_file);
    displayImages(filesArray);


    function resetAnnotations() {
        annotations = {};
        labelSequences = {};
        const annotationBoxes = document.querySelectorAll('.annotation-box');
        annotationBoxes.forEach(box => box.remove());
        updateJsonOutput();
        submitBtn.disabled = true;
    }

    function displayImages(urls) {
        urls.forEach(url => {
            const wrapper = document.createElement('div');
            wrapper.className = 'image-wrapper';
            const img = document.createElement('img');
            img.src = url;
            const filename = url.split('/').pop();
            img.dataset.filename = filename;
            annotations[filename] = [];
            labelSequences[filename] = 0;
            
            img.onload = () => {
                wrapper.appendChild(img);
                imageContainer.appendChild(wrapper);
                enableDrawingOnWrapper(wrapper, img);
            };
        });
    }

    function enableDrawingOnWrapper(wrapper, img) {
        let isDrawing = false, startX, startY, selectionBox = null;
        
        wrapper.addEventListener('mousedown', (e) => {
            e.preventDefault();
            isDrawing = true;
            const rect = wrapper.getBoundingClientRect();
            startX = e.clientX - rect.left;
            startY = e.clientY - rect.top;
            
            selectionBox = document.createElement('div');
            selectionBox.className = 'selection-box';
            wrapper.appendChild(selectionBox);
            
            selectionBox.style.left = `${startX}px`;
            selectionBox.style.top = `${startY}px`;
            selectionBox.style.width = '0px';
            selectionBox.style.height = '0px';
        });

        wrapper.addEventListener('mousemove', (e) => {
            if (!isDrawing) return;
            const rect = wrapper.getBoundingClientRect();
            const currentX = e.clientX - rect.left;
            const currentY = e.clientY - rect.top;
            
            const width = Math.abs(currentX - startX);
            const height = Math.abs(currentY - startY);
            const newX = Math.min(currentX, startX);
            const newY = Math.min(currentY, startY);
            
            selectionBox.style.left = `${newX}px`;
            selectionBox.style.top = `${newY}px`;
            selectionBox.style.width = `${width}px`;
            selectionBox.style.height = `${height}px`;
        });

        wrapper.addEventListener('mouseup', (e) => {
            if (!isDrawing) return;
            isDrawing = false;
            
            const pixelRect = {
                x: parseInt(selectionBox.style.left, 10),
                y: parseInt(selectionBox.style.top, 10),
                width: parseInt(selectionBox.style.width, 10),
                height: parseInt(selectionBox.style.height, 10)
            };

            wrapper.removeChild(selectionBox);

            if (isNaN(pixelRect.width) || isNaN(pixelRect.height) || pixelRect.width < 5 || pixelRect.height < 5) {
                return;
            }

            const displayedWidth = img.offsetWidth;
            const displayedHeight = img.offsetHeight;

            const proportionalRect = {
                x: pixelRect.x / displayedWidth,
                y: pixelRect.y / displayedHeight,
                width: pixelRect.width / displayedWidth,
                height: pixelRect.height / displayedHeight
            };

            const label = prompt('Enter a label for this selection:');
            if (label && label.trim() !== '') {
                saveAnnotation(wrapper, pixelRect, proportionalRect, label.trim());
            }
        });
    }

    function saveAnnotation(wrapper, pixelRect, proportionalRect, label) {
        const filename = wrapper.querySelector('img').dataset.filename;
        labelSequences[filename]++;
        const annotationData = {
            sequence: labelSequences[filename],
            image: filename,
            label: label,
            coordinates: proportionalRect 
        };
        annotations[filename].push(annotationData);
        submitBtn.disabled = false;
        
        const annotationBox = document.createElement('div');
        annotationBox.className = 'annotation-box';
        annotationBox.style.left = `${pixelRect.x}px`;
        annotationBox.style.top = `${pixelRect.y}px`;
        annotationBox.style.width = `${pixelRect.width}px`;
        annotationBox.style.height = `${pixelRect.height}px`;
        
        const annotationLabel = document.createElement('div');
        annotationLabel.className = 'annotation-label';
        annotationLabel.textContent = `${labelSequences[filename]}: ${label}`;
        annotationBox.appendChild(annotationLabel);
        wrapper.appendChild(annotationBox);
        updateJsonOutput();
    }
    
    function updateJsonOutput() {
        if (Object.keys(annotations).length === 0) {
            jsonOutput.textContent = 'No data extracted yet.';
            return;
        }
        const sortedAnnotations = {};
        for (const filename in annotations) {
            sortedAnnotations[filename] = [...annotations[filename]].sort((a, b) => a.sequence - b.sequence);
        }
        jsonOutput.textContent = JSON.stringify(sortedAnnotations, null, 2);
    }

    resetBtn.addEventListener('click', resetAnnotations);

    cancelBtn.addEventListener('click', () => {
        window.location.href = '/upload';
    });

    submitBtn.addEventListener('click', async () => {
        const allAnnotations = Object.values(annotations).flat();
        if (allAnnotations.length === 0 || !currentSessionId) {
            alert('Please label at least one area and ensure session ID is set before processing.');
            return;
        }

        loader.classList.remove('hidden');
        if(resultsContainer) resultsContainer.classList.add('hidden');
        if(audioPlayerContainer) audioPlayerContainer.innerHTML = '';

        const sortedAnnotations = allAnnotations.sort((a, b) => {
            if (a.image < b.image) return -1;
            if (a.image > b.image) return 1;
            return a.sequence - b.sequence;
        });

        try {
            const response = await fetch('/process', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    annotations: sortedAnnotations,
                    session_id: currentSessionId
                }),
            });

            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.error || 'Failed to process annotations.');
            }

            const result = await response.json();
            alert("Processing successful! Cropped files saved on the server.");
            console.log(result);
            
            const filepathInput = document.getElementById("filepath");
            if (filepathInput) {
                filepathInput.value = result.pdf_path || "";
                console.log("PDF path set to hidden field:", filepathInput.value);
            }

            let upload_ocr_form = document.getElementById("upload_ocr_form");
            if (upload_ocr_form) {
                upload_ocr_form.submit();
            }


        } catch (error) {
            alert(`Error: ${error.message}`);
        } finally {
            loader.classList.add('hidden');
        }
    });
});